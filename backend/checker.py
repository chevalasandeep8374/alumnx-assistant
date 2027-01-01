"""Check with plain code that every number, date and link of an answer stands in the text it came from.

It compares values, not spelling: ₹20,060, Rs 20060 and 20,060/- are the same price. It also compares
kinds: ₹6 does not pass because the text says "6 weeks", and 9 AM does not pass for 9 PM.

It cannot see a right number next to the wrong thing, or a wrong number written as a word.
"""

import re
import unicodedata
from decimal import Decimal
from typing import NamedTuple

NUMBER = r"\d{1,3}(?:,\d{2,3})*,\d{3}(?:\.\d+)?|\d+(?:\.\d+)?"  # 1,25,000 and 125,000 and 7.2
TO = r"\s*(?:-|\bto\b|\band\b|\buntil\b|\btill\b|\bse\b)\s*"  # between the two ends of a range
MONTH = (
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|(?-i:May)|june?|july?|aug(?:ust)?|sept?(?:ember)?"
    r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
DAY = r"(\d{1,2})(?:st|nd|rd|th)?\b"
YEAR = r"(?:,?\s*(\d{4})\b)?"
HALF = r"([ap])\.?m(?![a-z])\.?"  # am or pm
AMOUNTS = {"lakh": 100_000, "lac": 100_000, "lpa": 100_000, "crore": 10_000_000, "thousand": 1000, "k": 1000}
AMOUNT = r"(lakh|lac|lpa|crore|thousand|k)s?\b"
RUPEES = r"(?:₹|(?<![a-z])(?:rs|inr|rupees?)\.?)"
ENDINGS = r"(?:com|in|org|net|io|ai|co|dev|app|edu|gov|me|info|ly|gle|gl|be|xyz|site|online|page|link|academy|us|uk)"
REST = r"[^\s<>()\[\]\"'|]"
# "The documents do not mention instalments", "There is no information about it" or "We do not state the price".
NOT_THERE = re.compile(
    r"\b(?:documents?|sections?|information)\b[^.!?]{0,60}(?:\bnot|n['’]t|\bnahin?)\b"
    r"|\bno\s+(?:\w+\s+)?(?:information|mention)\b"
    r"|(?:\bnot|n['’]t)\s+(?:yet\s+)?(?:stated?|mention(?:ed)?|specif(?:y|ied)|publish(?:ed)?|disclosed?)\b"
    r"|\bmention\s+nahin?\b", re.IGNORECASE
)
WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")

# A visitor's own number may come back when it is small, like an age or years of experience.
# A bigger one could be a price without a sign: "Is the fee 15000?"
SMALL = 100


class Fact(NamedTuple):
    kind: str
    value: object
    written: str


def says_not_there(answer):
    """Whether the answer only tells that the information is missing. That is no answer, so it must become a refusal."""
    return bool(NOT_THERE.search(answer))


def is_quoted(quote, source):
    """Whether every word of a quote stands in the source. A model may leave out the middle of a long row, so the order
    is not compared."""
    words = words_of(quote)
    return bool(words) and words <= words_of(source)


def words_of(text):
    return set(re.findall(r"\w+", text.lower()))


def problems(answer, source, question=""):
    """Return what stands in the answer but not in the source, such as ["price ₹15,000"]. Empty means fine."""
    allowed = facts(source)
    numbers = all_numbers(source)
    typed = {fact.value for fact in facts(question) if fact.kind == "number" and fact.value < SMALL}
    answer = re.sub(r"^\s*\d{1,2}[.)]\s", "", answer, flags=re.MULTILINE)  # the numbers of a list
    wrong = [
        fact for fact in facts(answer)
        if not (fact.kind == "number" and fact.value in numbers | typed or is_in(fact, allowed, numbers))
    ]
    return list(dict.fromkeys(f"{fact.kind} {fact.written}" for fact in wrong))


def is_in(fact, allowed, numbers):
    same_kind = [other.value for other in allowed if other.kind == fact.kind]
    if fact.kind == "time":
        return any(fact.value & other for other in same_kind)
    if fact.kind == "date":
        return any(same_date(fact.value, other, numbers) for other in same_kind)
    return fact.value in same_kind


def same_date(date, other, numbers):
    """Every part that the answer gives must fit. A year may also stand elsewhere in the source."""
    if date[2] and not other[2]:
        return date[:2] == other[:2] and date[2] in numbers
    return all(part is None or part == other_part for part, other_part in zip(date, other))


def all_numbers(text):
    """Every number in a text, whatever it means, also those written as words."""
    text = clean(text)
    words = re.findall(r"[a-z]+", text.lower())
    return {to_number(number) for number in re.findall(NUMBER, text)} | {
        Decimal(value) for value, word in enumerate(WORDS, start=1) if word in words
    }


def facts(text):
    """Read one kind after the other. What was read is blanked, so 18 Jan is not also the number 18."""
    text = clean(text)
    found = []
    for kind, pattern, read in KINDS:
        def take(match):
            value = read(match)
            if value is None:
                return match[0]
            found.append(Fact(kind, value, match[0].strip()))
            return "¦" * len(match[0])
        text = pattern.sub(take, text)
    return found


def clean(text):
    """Write digits and dashes in one way, and complete ranges: "9 to 10 PM" becomes "9 PM to 10 PM"."""
    text = "".join(str(unicodedata.digit(char)) if char.isdigit() else char for char in text)
    text = re.sub("[\u2010-\u2015\u2212]", "-", text)
    text = regex(rf"\b(\d{{1,2}})((?:[:.]\d\d)?)({TO})(?=(\d{{1,2}})(?:[:.]\d\d)?\s*{HALF})").sub(add_half, text)
    text = regex(rf"\b({DAY})({TO})(?={DAY}\s*(?:of\s+)?{MONTH})").sub(r"\1 \5\3", text)  # 18 to 22 Jan
    text = regex(rf"({MONTH}\s*{DAY})({TO})(?={DAY})(?!{DAY}\s*(?:of\s+)?{MONTH})").sub(r"\1\4\2 ", text)  # Jan 18-22
    text = regex(rf"({DAY}\s*{MONTH})({TO})(?={DAY}\s*{MONTH}\s*(\d{{4}})\b)").sub(add_year(3, 6), text)
    return regex(rf"({MONTH}\s*{DAY})({TO})(?={MONTH}\s*{DAY},?\s*(\d{{4}})\b)").sub(add_year(2, 5), text)


def regex(pattern):
    return re.compile(pattern, re.IGNORECASE)


def add_half(match):
    """In "9 to 10 PM" both are PM, but in "11 to 1 PM" the first is AM."""
    first, minutes, to, second, half = match.groups()
    if int(first) % 12 > int(second) % 12:
        half = "a" if half.lower() == "p" else "p"
    return f"{first}{minutes} {half}m{to}"


def add_year(first_month, second_month):
    """In "18 Jan to 26 Feb 2027" both have the year 2027, but "28 Dec to 3 Jan 2027" starts a year earlier."""
    def add(match):
        year = int(match[match.re.groups]) - (to_month(match[first_month]) > to_month(match[second_month]))
        return f"{match[1]} {year}{match[4]}"
    return add


def to_number(text):
    return Decimal(text.replace(",", ""))


def to_month(name):
    return MONTHS.index(name[:3].lower()) + 1


def read_date(day, month, year):
    return int(day) if day else None, month if isinstance(month, int) else to_month(month), int(year) if year else None


def read_link(match):
    """Return the link in one spelling, or None for a missing space after a full stop: "fees.In"."""
    link = re.sub(r"^(?:https?://)?(?:www\.)?", "", match[0], flags=re.IGNORECASE).rstrip(".,;:!?/*")
    if re.search(r"\.[A-Z][a-z]+$", link):
        return None
    return link.lower()


def read_time(match):
    """Return minutes after midnight. "7:30" without AM or PM can be both."""
    hour, minute = int(match[1]), int(match[2] or 0)
    if match.re.groups == 3:
        return frozenset({hour % 12 * 60 + minute + (720 if match[3].lower() == "p" else 0)})
    return frozenset({hour * 60 + minute, hour * 60 + minute + 720} if hour < 12 else {hour * 60 + minute})


def read_price(match):
    number, amount = match[1], match[2] if match.re.groups == 2 else None
    return to_number(number) * AMOUNTS[amount.lower()] if amount else to_number(number)


# The order matters: an email holds a link, and a date or a price holds plain numbers.
KINDS = [(kind, regex(pattern), read) for kind, pattern, read in (
    ("email", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", lambda m: m[0].lower()),
    ("link", rf"(?:https?://|www\.){REST}+", read_link),
    ("link", rf"(?<![\w.-])(?:(?:[a-z0-9-]{{2,}}\.)+{ENDINGS}\b(?:/{REST}*)?|[a-z0-9]\.{ENDINGS}/{REST}+)", read_link),
    ("time", rf"\b(\d{{1,2}})(?:[:.](\d\d))?(?::\d\d)?\s*{HALF}", read_time),
    ("time", r"\b([01]?\d|2[0-3]):([0-5]\d)(?::\d\d)?\b", read_time),
    ("date", r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda m: read_date(m[3], int(m[2]), m[1])),
    ("date", r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b", lambda m: read_date(m[1], int(m[2]), m[3])),
    ("date", rf"{MONTH}\s*{DAY}{YEAR}", lambda m: read_date(m[2], m[1], m[3])),
    ("date", rf"\b{DAY}\s*(?:of\s+)?{MONTH}{YEAR}", lambda m: read_date(m[1], m[2], m[3])),
    ("date", rf"{MONTH},?\s*(\d{{4}})\b", lambda m: read_date(None, m[1], m[2])),
    ("date", MONTH, lambda m: read_date(None, m[1], None) if m[1][0].isupper() and m[1] != "May" else None),
    ("phone", r"(?<![\w,.])\+?\(?\d(?:[ ()-]*\d){9,12}(?!\d)", lambda m: re.sub(r"\D", "", m[0])[-10:]),
    ("percentage", rf"({NUMBER})\s*(?:%|per\s?cent\b)", lambda m: to_number(m[1])),
    ("price", rf"{RUPEES}\s*({NUMBER})(?:\s*{AMOUNT})?(?:\s*/-)?", read_price),
    ("price", rf"(?<![\w.,])({NUMBER})\s*{AMOUNT}(?:\s*rupees?\b)?", read_price),
    ("price", rf"(?<![\w.,])({NUMBER})\s*(?:/-|₹|(?:rupees?|rs|inr)\b)", read_price),
    ("number", rf"(?<![\w.,])({NUMBER})", lambda m: to_number(m[1])),
)]
