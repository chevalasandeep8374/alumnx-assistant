"""Removes email, links, phone numbers and the person's name from a resume, before any AI call. Plain code, no AI.

When in doubt it removes a word too much, but never a year or a date: they show how long somebody has worked.
"""

import re
from itertools import pairwise, takewhile

# A long word at the end of a line is often cut after a hyphen, so an address can go on in the next line.
DOMAIN = r"(?:[\w-]*-\n)?(?:[\w-]+\n?\.(?:\n(?=[a-z]))?)+[A-Za-z]{2,}(?!\w)"
EMAIL = re.compile(
    rf"(?<![\w.+-])(?:[\w.+-]*[-_]\n)?[\w.+'-]++@\n?{DOMAIN}"
    rf"|(?<![\w.+-])[a-z\d._+-]++[ \n]?@ ?(?:{DOMAIN}|[a-z][a-z\d-]{{2,}})"  # me @ example.com
    r"|(?<![\w.+-])[\w.+-]++ ?[(\[{] ?(?i:at) ?[)\]}] ?[\w-]+(?:(?:\.| ?[(\[{] ?(?i:dot) ?[)\]}] ?)[\w-]+)+"
    r"|(?<![\w.+-])[\w.+-]++ (?i:at) [\w-]+(?: (?i:dot) [\w-]+)+"  # me at example dot com
)

ENDING = r"(?:com|COM|org|ORG|net|in|io|ai|dev|app|me|co|edu|gov|info|tech|xyz|site|online|page|link|blog|ly|gl|us|uk)"
WRAPPED = r"(?:(?<=-)\n\w[^\s|•]*|(?<=/)\n[a-z\d][\w-]*(?=\s*(?:$|[\n|•])))*"
NO_LINK = r"(?i:(?:asp|ado|vb|ml)\.net|(?:socket|draw|java)\.io|(?:h2o|fast)\.ai|booking\.com)(?![\w/-]|\.\w)"
LINK = re.compile(
    r"(?<!\w)(?:(?i:(?:https?|ftp)://|mailto:|www\.)[^\s|•]+"
    rf"|(?<![@.-])(?!{NO_LINK})(?:[\w-]+\.)*(?!\d+\.)[\w-]{{2,}}\.{ENDING}(?![\w-])(?:[/:?#][^\s|•]*)?"
    rf"|(?:t\.me|x\.com)/[^\s|•]+){WRAPPED}"
)
SITES = ("linkedin", "github", "gitlab", "twitter", "instagram", "facebook", "skype", "telegram", "medium", "kaggle",
         "leetcode", "hackerrank")
HANDLE = re.compile(  # LinkedIn: meerasamplekar, GitHub | arjun-testwala
    rf"(?i)\b(?P<site>{'|'.join(SITES)})(?: (?:id|profile|handle|username))?"
    r"(?:\s*:\s*@?|\s*[|-]\s*@?(?=[\w./-]*[\d_./-]))(?P<handle>[\w./-]{3,})(?=\s*(?:$|[|,;•\t\n]))"
)
AT_HANDLE = re.compile(r"(?<!\S)@[a-z][\w.]{2,}")

NUMBER = re.compile(
    r"(?P<label>(?i:\b(?:phone|mobile|mob|cell|tel|telephone|ph|contact|call|whatsapp|fax)\b|[☎✆📞📱])"
    r"[^\w+(]{0,3}(?:(?i:no|number)\b[^\w+(]{0,3})?)?"
    r"(?P<phone>(?:(?<![\w+])(?P<plus>\(?\+ ?\(?)(?=[17]\D|\d\d))?(?P<bracket>\()?(?<!\d)(?<!\d[.,])(?P<first>\d+))"
)
NEXT_PART = re.compile(r"(?P<gap>[ ().–-]{1,3}|\n)(?P<part>\d+)")
DATE = re.compile(r"(?:19|20)\d\d(?:(?:0[1-9]|1[0-2])(?:[0-3]\d)?)?")  # 2024, 202403 or 20240315

TITLE = re.compile(r"(?i)^\W*(?:resume|curriculum vitae|cv|bio-?data)\b\W*(?:of\b\W*)?")
NAME_LABEL = re.compile(
    r"(?im)^[^\w\n]*(?:(?:full|first|middle|last|candidate|applicant|father|mother|guardian|husband|spouse)(?:['’]?s)?\s+)*"
    r"name(?:\s+of\s+(?:the\s+)?(?:candidate|applicant|father|mother))?(?:\s*[:|\t-]\s*|\n)(.+)$"
    r"|\b[SDW]/[Oo]\b\W*(.+)$"
)
# Meera, D'Souza, Anne-Marie or K. The range holds the Indian scripts, whose vowel signs are no letters for Python.
NAME_WORD = re.compile(r"[^\W\d_](?:[^\W\d_]|[\u0900-\u0dff]|['’](?=\w)|[.-](?=[^\Wa-z\d_]))*\.?")
END_OF_NAME = re.compile(r"[|,•·;:/(\[\t]|\s[–—-]\s")
LONGEST_NAME = 4  # words
TOP_LINES = 4

# Words that are no part of a name. A heading also ends the top of the page, where a name can stand without a label.
HEADINGS = frozenset("""about academic achievements activities awards career certificates certifications contact courses
declaration details education experience hobbies interests internship internships key languages links me objective
personal professional profile projects publications qualification qualifications references skills strengths summary
technical tools training work""".split())
NOT_NAMES = HEADINGS | set(SITES) | set("""
a address administrator age ai airflow algorithms an analysis analyst analytics and android angular api apis
application applications apprentice architect architecture associate automation aws azure bachelor backend banking bca
bcom be bi big birth bsc btech business c chatbot class cloud college company computer consultant css curriculum cv
data database date degree designer developer development devops diploma director django dob docker drive drupal e
email engineer engineering english excel executive expert express fastapi father female finance flask for founder
freelance freelancer fresher frontend full gcp gen gender generative git google graduate hadoop head hindi hr html
human in india information institute intelligence intern java javascript jenkins js junior kafka keras kubernetes
langchain langgraph laravel lead learning linux llm llms machine made make male manager marital marketing married
master mba mca mcom member microsoft ml mlops mob mobile mongodb mother msc mtech mysql name nationality natural node
nodejs nosql numpy of office operations oracle pandas ph phd phone php place portfolio postgresql principal private
processing product professional professor program programmer programming project python pytorch qa quality rag react
redis religion resources rest resume retail sales salesforce sap scala scholar school science scientist scikit-learn
security selenium senior sex signature single skill software solutions spark specialist spring sql stack staff
statistics status student support system systems tableau tamil teacher team technician technologies technology tel
telephone telugu tensorflow test tester testing the to trainee trainer typescript ui university up used user using ux
vice visualization vitae vue web whatsapp windows with wordpress worked xii
""".split())
# Names that are also a skill, a month or a common word. Standing alone, they stay in the text.
ALSO_WORDS = frozenset("""april august crystal deep dev grace hope jasmine joy julia june mark may pascal power prompt ruby
swift will""".split())


def redact(text):
    """Return the text with marks such as [email] instead of what tells who the person is."""
    emails = [re.split(r"[@(\[{]| at ", match[0], maxsplit=1)[0] for match in EMAIL.finditer(text)]
    text = EMAIL.sub("[email]", text)
    links = [_owner(match[0]) for match in LINK.finditer(text)]
    text = LINK.sub("[link]", text)
    links += [match["handle"] for match in HANDLE.finditer(text)]
    text = AT_HANDLE.sub("[link]", HANDLE.sub(r"\g<site>: [link]", text))
    text = _without_phones(text)
    return _without_names(text, _names(text, emails, links))


def without_contacts(text):
    """For job posts, which can hold the email or phone number of a recruiter."""
    return _without_phones(AT_HANDLE.sub("[link]", LINK.sub("[link]", EMAIL.sub("[email]", text))))


def _owner(link):
    """Return the part of a link that can hold a name: the site, and the first part of the path."""
    host, *path = re.sub(r"(?i)^(?:\w+:(?://)?)?(?:www\.)?", "", link.replace("\n", "")).split("/")
    owners = [part for part in path if part.casefold() not in ("", "in", "pub", "profile", "users", "u")]
    return " ".join([host.rpartition(".")[0], *owners[:1]])


def _without_phones(text):
    done, position = "", 0
    while number := NUMBER.search(text, position):
        end = _end_of_phone(text, number)
        done += text[position:number.start("phone")] + "[phone]" if end else text[position:number.end()]
        position = end or number.end()
    return done + text[position:]


def _end_of_phone(text, number):
    """Return where this phone number ends, or None when it is something else, such as "2019 - 2023"."""
    first, end = number["first"], number.end()
    if len(first) >= 10:
        return end
    city_code = not DATE.fullmatch(first) and (number["bracket"] or re.fullmatch(r"0\d{2,4}", first))  # 040 or (080)
    free = number["label"] or number["plus"] or city_code  # these may be written in any way
    least = 7 if number["label"] else 8 if number["plus"] else 10
    most = _most_digits(first, number["plus"])
    if not free and not _is_plain(first, " "):
        return None
    parts = [first]
    while following := NEXT_PART.match(text, end):
        gap, part, digits = following["gap"], following["part"], len("".join(parts))
        if digits + len(part) > most or not free and not _is_plain(part, gap):
            break
        if digits >= least and (gap == "\n" or not _is_plain(part, " ")):
            break  # complete already, so this is what comes after it
        parts.append(part)
        end = following.end()
    enough = len("".join(parts)) >= least and not all(map(DATE.fullmatch, parts))
    return end if enough else None


def _most_digits(first, plus):
    """An Indian number has 10 digits, after 91, 0 or 0091 even more. Numbers of other countries have up to 13."""
    if first == "91":
        return 12
    if first.startswith("0"):
        return 14 if first.startswith("00") else 11
    return 13 if plus else 10


def _is_plain(part, gap):
    """Without a label or a plus, only simple groups of digits can be a phone number."""
    return len(part) > 1 and gap in (" ", ".", "-") and not DATE.fullmatch(part)


def _names(text, emails, links):
    """Find the name: after a label, or the line that agrees with the email or a link, or the top of the page."""
    labelled = [word for match in NAME_LABEL.finditer(text) for word in _start_of(match[1] or match[2])[0]]
    lines = [TITLE.sub("", line) for line in text.split("\n")]
    return labelled + (_like(emails, lines) or _like(links, lines) or _at_the_top(lines))


def _start_of(line):
    """Return the words at the start of a line that can be a name, and whether nothing follows them there."""
    words = END_OF_NAME.split(line, maxsplit=1)[0].split()
    name = list(takewhile(_can_be_name, words))
    return (name, name == words) if len(name) <= LONGEST_NAME else ([], False)


def _can_be_name(word):
    return NAME_WORD.fullmatch(word) and not word[0].islower() and word.casefold().replace(".", "") not in NOT_NAMES


def _like(addresses, lines):
    """"meera.samplekar" shows that the line "Meera Samplekar" is the name, wherever it stands."""
    letters = [re.sub(r"[\W\d_]", "", address).casefold() for address in addresses]
    parts = {part.casefold() for address in addresses for part in re.split(r"[\W\d_]+", address)}

    def fits(word):
        word = word.strip(".").casefold()
        return len(word) > 2 and word in parts or len(word) > 3 and any(word in address for address in letters)

    found = []
    for line in lines:
        words, alone = _start_of(line)
        places = [place for place, word in enumerate(words) if fits(word)]
        if places:
            found += words if alone and len(places) == 1 else words[places[0]:places[-1] + 1]
    return found


def _at_the_top(lines):
    """Without any hint, the name is the first line that can be one, before the first heading."""
    top = takewhile(lambda line: not is_heading(line), lines[:TOP_LINES])
    starts = [_start_of(line) for line in top] + [([], False)]
    for (words, alone), (second, second_alone) in pairwise(starts):
        if len(words) > 1:
            return words
        if alone and words and len(words[0]) > 2:  # a large name often has two lines
            return words + (second if second_alone and len(second) == 1 else [])
    return []


def is_heading(line):
    words = re.findall(r"\w+", line.casefold())
    return bool(words) and HEADINGS.issuperset(words)


def _without_names(text, names):
    """Remove the whole name and each longer word of it, also in "meera_samplekar99"."""
    words = {name.strip(".").casefold() for name in names}
    long = {word for word in words if len(word) > 2} or words
    if not words:
        return text
    one, each = ("|".join(map(re.escape, sorted(some, key=len, reverse=True))) for some in (long, words))
    name = re.compile(
        rf"(?i)(?<![^\W_])(?:(?:{each})[\W_]{{1,3}})*(?:{one})(?:[\W_]{{0,3}}(?:{each})(?![^\W\d_]))*(?![^\W\d_])"
    )
    return name.sub(lambda match: match[0] if match[0].casefold() in ALSO_WORDS else "[name]", text)
