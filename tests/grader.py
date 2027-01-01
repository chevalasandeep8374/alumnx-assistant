"""Decide with plain code whether an answer to one of the 40 questions is right. No AI.

"wordings" is a fixed list, in English and Hinglish: one of them must be in the answer. "exact" is for numbers, prices,
dates, names and links: the same value must be there. Only its spelling may differ, such as 20060 and ₹20,060.

It cannot see a wrong sentence beside the right facts.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import checker  # noqa: E402

QUESTIONS = json.loads((ROOT / "tests" / "questions_40.json").read_text(encoding="utf-8"))


def grade(row, text, answered, sources, refusals):
    """Return why the answer is wrong. An empty text means that it is right.

    "refusals" holds our two fixed texts: "not there", and "off topic" for a message that is not about Alumnx.
    """
    if row["kind"] == "unknown":
        return not_refused(row, text, answered, sources, refusals)
    if not answered:
        return "It gave no answer."
    missing = [name(fact) for fact in row["facts"] if not holds(text, fact)]
    wrong = [value for value in row.get("never", []) if has_value(text, value)]
    reasons = [f"Missing: {', '.join(missing)}."] * bool(missing) + [f"It must not say {', '.join(wrong)}."] * bool(wrong)
    return " ".join(reasons + ["It names no source."] * (not sources))


def not_refused(row, text, answered, sources, refusals):
    """Only our own fixed refusal counts, word by word. So no half answer can hide behind a "sorry"."""
    if text == refusals["not there"] and answered is False and not sources:
        return ""
    if row.get("also_refused") == "off topic" and text == refusals["off topic"]:
        return ""
    return "It was not refused."


def holds(text, fact):
    if "exact" in fact:
        return any(has_value(text, value) for value in fact["exact"])
    return any(has_words(text, wording) for wording in fact["wordings"])


def has_words(text, wording):
    """The words in this order. The last one may have an ending, such as "project" in "projects"."""
    return re.search(rf"(?<!\w){re.escape(plain(wording))}", plain(text)) is not None


def has_value(text, value):
    """A price, date, time or link is compared by its value, everything else letter by letter."""
    wanted = [fact for fact in checker.facts(value) if fact.kind != "number"]
    if not wanted:
        return re.search(rf"(?<!\w){re.escape(plain(value))}(?!\w)", plain(text)) is not None
    found, numbers = checker.facts(text), checker.all_numbers(text)
    return all(
        checker.is_in(fact, found, numbers)
        or fact.kind == "price" and any(other.kind == "number" and other.value == fact.value for other in found)
        for fact in wanted
    )


def plain(text):
    """Small letters, and no difference between "don't" and "do not", or "4-hour" and "4 hour"."""
    text = text.lower().replace("’", "'").replace("can't", "can not").replace("cannot", "can not").replace("n't", " not")
    return " ".join(re.sub(r"[-\u2010-\u2015*_,;:()\"“”]", " ", text).split())


def name(fact):
    return fact.get("exact", fact.get("wordings"))[0]
