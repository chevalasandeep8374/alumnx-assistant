"""Ask the 40 questions with the real AI and save every answer. Each run has its own file, which is never overwritten.

Run it from the project root: backend\\.venv\\Scripts\\python tests\\ask_40.py first

When the connection, the key or the budget fails, it stops. The same command then goes on with the same question, so a
broken connection never counts as a wrong answer. All chats are marked as test data, and the dashboard leaves them out.
"""

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import psycopg

import grader  # it also finds the folder "backend"
import agent
import answer
import chats
import database
import gemini
from search import all_sections
from settings import REQUESTS_PER_MINUTE

RESULTS = Path(__file__).with_name("results_40")
MOST_USD = 0.15
ROOM_USD = 0.01  # no question has cost that much, so a run never ends above the limit
CALLS_PER_QUESTION = 9  # at most, so that no question has to wait for its turn while its time is measured
KINDS = {"known": "Known questions", "follow-up": "Follow-ups", "unknown": "Unknown questions that were refused"}


class Stopped(Exception):
    """The question was not really asked, so it is not counted. The run can go on later."""


def main(name):
    path = RESULTS / f"{name}.json"
    run = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"name": name, "chats": [], "results": []}
    try:
        ask_all(run, path)
    except Stopped as problem:
        print(f"\nStopped after {len(run['results'])} of {len(grader.QUESTIONS)} questions: {problem}")
        return 1
    print_summary(run)
    return 0


def ask_all(run, path, questions=grader.QUESTIONS):
    """Ask every question that has no result yet, one after the other."""
    refusals = {"not there": answer.with_contact(answer.NOT_THERE, all_sections()), "off topic": agent.OFF_TOPIC}
    for row in questions:
        if any(result["number"] == row["number"] for result in run["results"]):
            continue
        spent = cost_of(run["chats"])
        if spent + ROOM_USD > MOST_USD:
            raise Stopped(f"this run cost {spent:.4f} USD, and the limit is {MOST_USD} USD.")
        wait_for_room()
        result = ask(row, run)
        result["reason"] = result.pop("error") or grader.grade(
            row, result["answer"], result["answered"], result["sources"], refusals)
        result["passed"] = not result["reason"]
        run["results"].append(result)
        save(run, path)
        print(f"{'pass' if result['passed'] else 'FAIL'}  {row['number']}. {row['question'][:60]}  {result['reason']}", flush=True)


def ask(row, run):
    """Send one question through the real agent, in a new chat or in the chat of the question before it."""
    if "after" in row:
        visitor, chat = next(result["chat"] for result in run["results"] if result["number"] == row["after"])
    else:
        visitor, chat = new_chat(row["question"])
        run["chats"].append(chat)
    before = newest_message(chat)
    started = time.perf_counter()
    state, problem = send(row["question"], visitor, chat)
    seconds = time.perf_counter() - started
    not_checked = state.get("text", "").startswith(answer.NOT_CHECKED)
    if not_checked or "error" in state and (problem is None or is_connection(problem)):
        forget(chat, before)
        raise Stopped(state["error"][1] if "error" in state else state["text"])
    understood, draft = state.get("understood"), state.get("draft")
    return {
        "number": row["number"], "kind": row["kind"], "question": row["question"],
        "answer": state.get("text") or state["error"][1],
        "answered": state.get("answered"), "sources": state.get("sources", []),
        "error": f"The agent failed: {agent.reason(problem)}." if "error" in state else "",
        "retried": state.get("retried", False), "first_try": state.get("problem"),  # why the first draft was refused
        "cost_usd": sum(step["cost_usd"] for step in state.get("steps", [])) or cost_after(chat, before),
        "seconds": round(seconds, 1), "steps": [step["step"] for step in state.get("steps", [])],
        "lane": state.get("lane"), "understood": understood and understood.model_dump(),
        "complete_question": state.get("question"), "draft": draft and draft.model_dump(),
        "sections": [section.heading for section in state.get("sections", [])] if not state.get("retried") else "all",
        "asked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "chat": [visitor, chat],
    }


def send(question, visitor, chat):
    """Return the last state of the agent, and the error behind it, which the agent hides from visitors."""
    problems, friendly = [], agent.friendly

    def remember(error):
        problems.append(error)
        return friendly(error)

    agent.friendly = remember
    try:
        return agent.run(question, uuid4(), visitor, chat, "the 40 questions"), problems[0] if problems else None
    finally:
        agent.friendly = friendly


def is_connection(problem):
    """Whether Gemini or the database could not be reached or refused the key. A useless reply is a real failure."""
    if isinstance(problem, gemini.GeminiError):
        return isinstance(problem, gemini.Unavailable) or problem.status is not None
    return isinstance(problem, (psycopg.OperationalError, OSError))


def new_chat(question):
    """A new visitor for every chat, because one visitor may send only 20 messages in 10 minutes."""
    with database.connect() as connection:
        visitor, chat = connection.execute(
            "with visitor as (insert into visitors default values returning id)"
            " insert into conversations (visitor_id, title, is_test) select id, %s, true from visitor returning visitor_id, id",
            [chats.title_of(question)]
        ).fetchone()
    return str(visitor), str(chat)


def newest_message(chat):
    with database.connect() as connection:
        return connection.execute("select coalesce(max(id), 0) from messages where conversation_id = %s", [chat]).fetchone()[0]


def forget(chat, before):
    """Remove the message that got no real answer, so the next try finds the same chat as this one. Its cost stays."""
    with database.connect() as connection:
        connection.execute("delete from messages where conversation_id = %s and id > %s", [chat, before])


def cost_of(all_chats):
    """The real cost of a run from the database, with everything that was asked again."""
    with database.connect() as connection:
        return float(connection.execute(
            "select coalesce(sum(cost_usd), 0) from model_calls where conversation_id = any(%s::uuid[])", [all_chats]
        ).fetchone()[0])


def cost_after(chat, before):
    """The cost of a question that ended with an error."""
    with database.connect() as connection:
        return float(connection.execute(
            "select coalesce(sum(cost_usd), 0) from model_calls where conversation_id = %s and message_id > %s", [chat, before]
        ).fetchone()[0])


def wait_for_room():
    """All requests of the last minute count. gemini.py also counts them, so the limit holds in any case."""
    while sum(turn > time.monotonic() - gemini.MINUTE for turn in gemini.turns) + CALLS_PER_QUESTION > REQUESTS_PER_MINUTE:
        time.sleep(1)


def save(run, path):
    """Write a second file first, so a broken save cannot destroy the results that are there."""
    path.parent.mkdir(exist_ok=True)
    new = path.with_suffix(".new")
    new.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    new.replace(path)


def print_summary(run):
    results = run["results"]
    slowest = max(results, key=lambda result: result["seconds"])
    print(f"\nRun \"{run['name']}\"")
    for kind, words in KINDS.items():
        rows = [result for result in results if result["kind"] == kind]
        print(f"{words}: {sum(result['passed'] for result in rows)} of {len(rows)}")
    print(f"Score: {sum(result['passed'] for result in results)} of {len(results)}")
    print(f"Retries: {sum(result['retried'] for result in results)}")
    print(f"Cost: {cost_of(run['chats']):.4f} USD, on average {sum(r['cost_usd'] for r in results) / len(results):.5f} per question")
    print(f"Slowest answer: {slowest['seconds']} seconds, question {slowest['number']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(*sys.argv[1:2] or ["first"]))
