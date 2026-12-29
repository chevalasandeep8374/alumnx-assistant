"""Download the Knowledge Base, split it at its headings and save it for search.

Run from the project root: backend\\.venv\\Scripts\\python backend\\load_knowledge.py
If the document has not changed, it stops before any paid call.
"""

import hashlib
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

import httpx
import psycopg

import database
import gemini
from settings import EMBEDDING_MODEL, KNOWLEDGE_BASE_URL

HEADING = re.compile(r"(#{1,6}) +(.+)")
PICTURE = re.compile(r"!\[[^\]]*\](\[[^\]]*\]|\([^)]*\))|^\[[^\]]+\]: *<?data:.*$", re.MULTILINE)
TABLE_LINE = re.compile(r"\|( *:?-+:? *\|)+")
ESCAPED = re.compile(r"\\([^a-zA-Z0-9\s])")


class LoadError(Exception):
    """The document cannot be used. The sections already saved stay as they are."""


class Section(NamedTuple):
    heading: str  # with the names of its parents: "3. Our programs > 3.1 AI FDE Accelerator > The two plans"
    text: str


def download():
    try:
        reply = httpx.get(KNOWLEDGE_BASE_URL, follow_redirects=True, timeout=30)
        reply.raise_for_status()
    except httpx.HTTPError as error:
        raise LoadError(f"the document could not be downloaded ({type(error).__name__})") from None
    return reply.content.decode("utf-8")


def split(markdown):
    """Start a new section at every heading. Text before the first heading becomes the introduction."""
    parents = []
    sections = [("Introduction", [])]
    for line in PICTURE.sub("", markdown).splitlines():
        heading = HEADING.match(line)
        if heading:
            level = len(heading[1])
            name = " ".join(clean(heading[2]).split())
            parents = [parent for parent in parents if parent[0] < level] + [(level, name)]
            sections.append((" > ".join(parent[1] for parent in parents), []))
        else:
            sections[-1][1].append(line)
    sections = [Section(heading, clean("\n".join(lines))) for heading, lines in sections]
    return sections if sections[0].text else sections[1:]


def clean(markdown):
    """Remove the marks and keep every word, number and link."""
    lines = [clean_row(line) if line.startswith("|") else line for line in markdown.splitlines()]
    text = "\n".join(line.rstrip() for line in lines if line is not None)
    text = re.sub(r"^( *)\* ", r"\1- ", text, flags=re.MULTILINE)  # list points
    text = re.sub(r"\[([^\]]*)\]\(([^)]*)\)", r"\1 (\2)", text)  # [name](link) becomes name (link)
    text = re.sub(r"(?<!\\)\*+", "", text)  # bold and italic
    text = ESCAPED.sub(r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def clean_row(line):
    """Return a table row as "cell | cell", or None for the line that only draws the table."""
    if TABLE_LINE.fullmatch(line.strip()):
        return None
    cells = re.split(r"(?<!\\)\|", line.strip())[1:-1]
    # A "|" inside a cell would look like a new column, so it becomes "/".
    return " | ".join(cell.strip().replace("\\|", "/") for cell in cells)


def lost_words(markdown, sections):
    """Return words and numbers that are in the document but not in the sections."""
    own_text = [f"{section.heading.split(' > ')[-1]} {section.text}" for section in sections]
    document = re.sub(r"[*\\]", "", PICTURE.sub("", markdown))  # a mark inside a word must not split it
    return Counter(re.findall(r"\w+", document)) - Counter(re.findall(r"\w+", " ".join(own_text)))


def version_of(sections):
    """A fingerprint of the cleaned text and the search model. It changes when either one changes."""
    return hashlib.sha256(repr((EMBEDDING_MODEL, sections)).encode()).hexdigest()[:12]


def is_loaded(version):
    with database.connect() as connection:
        return connection.execute("select 1 from kb_sections where version = %s limit 1", [version]).fetchone()


def replace_sections(version, sections, vectors):
    """Swap old for new in one transaction, so a visitor always sees one complete version."""
    rows = [
        (version, position, section.heading, section.text, str(vector))
        for position, (section, vector) in enumerate(zip(sections, vectors, strict=True))
    ]
    with database.connect() as connection:
        connection.execute("delete from kb_sections")
        connection.cursor().executemany(
            "insert into kb_sections (version, position, heading, text, embedding) values (%s, %s, %s, %s, %s)", rows
        )


def load(markdown):
    """Save the document if it is new. Return a sentence that says what happened."""
    sections = split(markdown)
    if len(sections) < 2:
        raise LoadError("the document has no headings, so this is probably not the Knowledge Base")
    lost = lost_words(markdown, sections)
    if lost:
        raise LoadError(f"cleaning would lose these words: {', '.join(list(lost)[:10])}")
    version = version_of(sections)
    if is_loaded(version):
        return f"Nothing to do: version {version} with {len(sections)} sections is already loaded. Cost: nothing."
    with ThreadPoolExecutor(max_workers=5) as pool:
        vectors = list(pool.map(lambda section: gemini.embed("load knowledge", section.text, section.heading), sections))
    replace_sections(version, sections, vectors)
    return f"Loaded version {version} with {len(sections)} sections."


if __name__ == "__main__":
    try:
        print(load(download()))
    except (LoadError, gemini.GeminiError) as error:
        sys.exit(f"Nothing was changed: {error}")
    except psycopg.Error as error:
        sys.exit(f"Nothing was changed. The database failed ({type(error).__name__}): run check_setup.py")
