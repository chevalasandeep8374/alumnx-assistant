"""Find the Knowledge Base sections that fit a question.

Try it from the project root: backend\\.venv\\Scripts\\python backend\\search.py
"""

import sys
from typing import NamedTuple

import database
import gemini

# Each list gives its best 6, and so does the joined list. With longer lists, a weak match in both
# would beat the best match in one: with 20 from each, 2 of 30 test questions lost their right section.
SECTIONS_WANTED = 6

BY_MEANING = """
    select id, heading, text from kb_sections
    order by embedding <=> %(vector)s::vector
    limit %(wanted)s
"""
# plainto_tsquery cleans the visitor's text and wants every word. We accept any word, so "&" becomes "|".
BY_KEYWORD = """
    select id, heading, text
    from kb_sections, cast(replace(plainto_tsquery('english', %(question)s)::text, '&', '|') as tsquery) as words
    where keywords @@ words
    order by ts_rank(keywords, words) desc, position
    limit %(wanted)s
"""


class Found(NamedTuple):
    id: int
    heading: str
    text: str
    places: dict  # its place in each list, such as {"meaning": 1, "keyword": 3}


def search(question, conversation_id=None, message_id=None):
    """Return the best 6 sections, best first. The cost is saved with the step "search"."""
    vector = gemini.embed("search", question, conversation_id=conversation_id, message_id=message_id)
    values = {"vector": str(vector), "question": question, "wanted": SECTIONS_WANTED}
    with database.connect() as connection:
        by_meaning = connection.execute(BY_MEANING, values).fetchall()
        by_keyword = connection.execute(BY_KEYWORD, values).fetchall()
    return join_lists(meaning=by_meaning, keyword=by_keyword)[:SECTIONS_WANTED]


def join_lists(**lists):
    """Join result lists by place (reciprocal rank fusion): each list gives 1 / (60 + place) points.

    Distances and keyword scores have different scales and cannot be added. Places can.
    """
    found = {}
    for name, rows in lists.items():
        for place, (id, heading, text) in enumerate(rows, start=1):
            found.setdefault(id, Found(id, heading, text, {})).places[name] = place
    return sorted(found.values(), key=points, reverse=True)


def points(section):
    return sum(1 / (60 + place) for place in section.places.values())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the Windows terminal cannot print the rupee sign otherwise
    while question := input("Question (empty to stop): ").strip():
        for number, section in enumerate(search(question), start=1):
            places = ", ".join(f"{name} place {place}" for name, place in section.places.items())
            print(f"{number}. {section.heading}  [{places}]\n   {' '.join(section.text.split())[:150]}")
