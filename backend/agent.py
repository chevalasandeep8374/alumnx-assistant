"""The agent: one box for each part of the route in CLAUDE.md. The boxes of lane A are in answer.py, those of lane B in
matching.py.

Draw it from the project root: backend\\.venv\\Scripts\\python backend\\agent.py
Paste the output into https://mermaid.live to see the picture.
"""

import logging
import threading
import traceback
from pathlib import Path
from uuid import UUID

from langgraph.graph import END, START, StateGraph

import chats
import feedback
import guard
from answer import LANE_A, LaneA, with_contact
from gemini import BudgetUsedUp, GeminiError, TooManyRequests, Unavailable
from jobs import JobsError
from matching import LANE_B
from recall import answer_from_chat
from search import all_sections
from understand import ASK_BACK, Understood, route, understand

log = logging.getLogger("uvicorn.error")

NO_SUCH_CHAT = (404, "This chat does not exist.")
TRY_AGAIN = (503, "Sorry, something went wrong on our side. Please try again in a moment.")
STILL_WORKING = (409, "I am still working on this message.")

GREETING = "Happy to help! You can ask me about our programs, fees, dates, placement support or a career in AI."
OFF_TOPIC = "I can only help with Alumnx AI Labs, careers in AI and jobs. What would you like to know about those?"
HUMAN = "I am an AI assistant, so I cannot solve this myself."
SORRY = "I am sorry about that."
NO_PORTAL = (503, "The jobs portal does not answer at the moment. Please try again in a minute.")


class State(LaneA, total=False):
    """What travels from box to box. Lane A adds its own fields."""

    visitor: UUID | None
    chat: UUID | None  # None: a new chat
    sent_id: UUID  # from the page. The same message sent again has the same id
    address: str
    error: tuple  # the status and the text for the visitor, when we stop early
    understood: Understood
    lane: str
    matches: list  # the jobs that lane B recommends
    answer_id: int
    steps: list  # what every step cost
    chat_total: dict


def guard_message(state):
    message = guard.clean(state["message"])
    error = guard.problem_with(message) or guard.over_limit(state["visitor"], state["address"])
    return {"message": message, "error": error} if error else {"message": message}


def load_memory(state):
    """The message is saved here, before the first AI call, so that every cost row can point to it."""
    opened = chats.open_chat(state["visitor"], state["chat"], state["message"], state["sent_id"])
    return opened or {"error": NO_SUCH_CHAT}


def understand_message(state):
    understood = understand(state["message"], state["earlier"], **state["ids"])
    feedback.judge_last_answer(state["ids"], understood)  # already here, so it also counts when the answer fails
    return {"understood": understood, "follow_up": understood.follow_up, "needs_facts": understood.needs_facts}


def choose_lane(state):
    return {"lane": route(state["understood"])}


def reply_and_record(state):
    understood, matches = state["understood"], state.get("matches", [])
    text = state.get("text") or ready_text(state["lane"], understood)
    saved = chats.save_answer(state["ids"], text, understood, state.get("answered"), state.get("sources", []), matches)
    return {"text": text, **saved}


def ready_text(lane, understood):
    """The replies for messages that need no lane."""
    if lane == "ask":
        return ASK_BACK
    if understood.intent == "human":
        text = with_contact(HUMAN, all_sections())
        return f"{SORRY} {text}" if understood.sentiment == "not_happy" else text
    return GREETING if understood.intent == "greeting" else OFF_TOPIC


def next_lane(state):
    return state["lane"] if state["lane"] in ("knowledge", "jobs", "chat") else "ready reply"


def answered_from_chat(state):
    return "yes" if "text" in state else "no"


def go_on(state):
    """Stop after an error, and when this message was answered before."""
    return "stop" if "error" in state or "answer_id" in state else "go on"


def build():
    graph = StateGraph(State)
    graph.add_node("guard", guard_message)
    graph.add_node("load memory", load_memory)
    graph.add_node("understand", understand_message)
    graph.add_node("route", choose_lane)
    graph.add_node("lane A", LANE_A)
    graph.add_node("lane B", LANE_B)
    graph.add_node("about this chat", answer_from_chat)
    graph.add_node("reply and record", reply_and_record)

    graph.add_edge(START, "guard")
    graph.add_conditional_edges("guard", go_on, {"go on": "load memory", "stop": END})
    graph.add_conditional_edges("load memory", go_on, {"go on": "understand", "stop": END})
    graph.add_edge("understand", "route")
    graph.add_conditional_edges("route", next_lane, {
        "knowledge": "lane A", "jobs": "lane B", "chat": "about this chat", "ready reply": "reply and record",
    })
    graph.add_conditional_edges("about this chat", answered_from_chat, {"yes": "reply and record", "no": "lane A"})
    graph.add_edge("lane A", "reply and record")
    graph.add_edge("lane B", "reply and record")
    graph.add_edge("reply and record", END)
    return graph.compile()


AGENT = build()
in_work = set()  # the sent_id of every message that we are answering now
lock = threading.Lock()


def run(message, sent_id, visitor, chat, address):
    """Answer one message, but never the same one twice at the same time. The page then asks again a little later."""
    with lock:
        if sent_id in in_work:
            return {"error": STILL_WORKING}
        in_work.add(sent_id)
    try:
        return last_state({"message": message, "sent_id": sent_id, "visitor": visitor, "chat": chat, "address": address})
    finally:
        in_work.discard(sent_id)


def last_state(state):
    """Send the message through the agent. The last state has "error" when there is no answer."""
    try:
        for state in AGENT.stream(state, stream_mode="values"):
            pass  # keep the last state, so that we know how far a failed message came
    except Exception as error:
        log.error("No answer for message %s: %s", state.get("ids", {}).get("message_id"), reason(error))
        return {**state, "error": friendly(error)}
    return state


def friendly(error):
    """The status and the text for the visitor. No answer is saved, so it never counts as an unanswered question."""
    if isinstance(error, BudgetUsedUp):
        return 503, with_contact(error.for_visitor, all_sections())  # here "try again" would not help
    if isinstance(error, Unavailable):
        return 429 if isinstance(error, TooManyRequests) else 503, error.for_visitor
    if isinstance(error, JobsError):
        return NO_PORTAL
    return TRY_AGAIN


def reason(error):
    """Describe an error for the log. Only our own errors are quoted, because others can hold private text."""
    if isinstance(error, (GeminiError, JobsError)):
        return str(error)
    ours = [frame for frame in traceback.extract_tb(error.__traceback__)
            if Path(frame.filename).parent == Path(__file__).parent]
    place = f"{Path(ours[-1].filename).name}, line {ours[-1].lineno}" if ours else "a library"
    return f"{type(error).__name__} in {place}"


if __name__ == "__main__":
    print(AGENT.get_graph(xray=True).draw_mermaid())
