"""The small test before a run of all 40 questions: the 5 that failed in the first run, question 22 three times, and the 10 new
questions of questions_new_10.json.

Run it from the project root: backend\\.venv\\Scripts\\python tests\\ask_small.py NAME [numbers of questions]
Each run has its own file in tests/results_small, which is never overwritten. All chats are marked as test data.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
from uuid import uuid4

import ask_40  # it also finds the folder "backend"
import agent
import answer
import grader
from search import all_sections

RESULTS = Path(__file__).with_name("results_small")
NEW = json.loads(Path(__file__).with_name("questions_new_10.json").read_text(encoding="utf-8"))
OLD = {row["number"]: row for row in grader.QUESTIONS}
ROWS = [OLD[number] for number in (19, 20, 33, 38, 39, 22, 22, 22)] + NEW


def grade(row, text, answered, sources, refusals):
    """Return why the answer is wrong, or an empty text. Known and unknown questions go to the grader of the 40."""
    if row["kind"] == "off topic":
        return "" if text == refusals["off topic"] and answered is None else "It was not called off topic."
    if row["kind"] != "two parts":
        return grader.grade(row, text, answered, sources, refusals)
    known, _, rest = text.partition("I could not find")
    unknown, _, contact = rest.partition("Please write to")
    reasons = [grader.grade({**row, "kind": "known"}, known, answered, sources, refusals)]
    if not any(grader.has_words(unknown, word) for word in row["not_known"]):
        reasons.append("It does not say which part is not known.")
    if any(grader.has_words(known, word) for word in row["not_known"]):
        reasons.append("It says something about the part that is not known.")
    if "support@alumnx.com" not in contact:
        reasons.append("The contact is missing.")
    return " ".join(filter(None, reasons))


def ask(row, refusals):
    visitor, chat = ask_40.new_chat(row["question"])
    state = agent.run(row["question"], uuid4(), visitor, chat, "the small test")
    draft, understood = state.get("draft"), state.get("understood")
    text = state.get("text") or state["error"][1]
    reason = "Not asked." if "error" in state else grade(row, text, state.get("answered"), state.get("sources", []), refusals)
    return {
        "number": row["number"], "kind": row["kind"], "question": row["question"], "answer": text,
        "passed": not reason, "reason": reason, "answered": state.get("answered"), "sources": state.get("sources", []),
        "intent": understood and understood.intent, "first_try": state.get("problem"), "retried": state.get("retried", False),
        "draft": draft and draft.model_dump(), "cost_usd": sum(step["cost_usd"] for step in state.get("steps", [])),
        "ai_seconds": sum(step["ms"] for step in state.get("steps", [])) / 1000, "chat": [visitor, chat],
    }


def main(name, *numbers):
    path = RESULTS / f"{name}.json"
    if path.exists():
        sys.exit(f"{path.name} is there already, and a result is never overwritten.")
    rows = [row for row in ROWS if not numbers or str(row["number"]) in numbers]
    refusals = {"not there": answer.with_contact(answer.NOT_THERE, all_sections()), "off topic": agent.OFF_TOPIC}
    with mock.patch("gemini.LONGEST_WAIT_FOR_A_TURN_SECONDS", 300), ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda row: ask(row, refusals), rows))
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for result in results:
        print(f"\n{'pass' if result['passed'] else 'FAIL'}  {result['number']}. {result['question']}\n   {result['answer']}")
        print(f"   {result['reason']} [{result['intent']}, answered {result['answered']}, first try: {result['first_try']}]")
    print(f"\n{sum(result['passed'] for result in results)} of {len(results)} passed, {sum(r['cost_usd'] for r in results):.4f} USD")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:])
