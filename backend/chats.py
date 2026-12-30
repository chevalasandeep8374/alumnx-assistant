"""Save and read visitors, chats and messages. Every read asks for the visitor, so nobody sees another one's chat."""

from collections import defaultdict

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import database
from settings import RECENT_MESSAGES, TITLE_LENGTH

STEP = "step, model, input_tokens, output_tokens, cost_usd::float8 as cost_usd, ms"


def open_chat(visitor, chat, message):
    """Save the visitor's message and return what came before it, or None when this visitor has no such chat."""
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        if chat is None:
            visitor = known_or_new(rows, visitor)
            chat = rows.execute(
                "insert into conversations (visitor_id, title) values (%s, %s) returning id", [visitor, title_of(message)]
            ).fetchone()["id"]
        memory = rows.execute(
            "update conversations set last_message_at = now() where id = %s and visitor_id = %s"
            " returning summary, summarized_until", [chat, visitor]
        ).fetchone()
        if memory is None:
            return None
        before = rows.execute(
            "select id, role, text from messages where conversation_id = %s and id > %s order by id",
            [chat, memory["summarized_until"]]
        ).fetchall()
        message_id = rows.execute(
            "insert into messages (conversation_id, role, text) values (%s, 'user', %s) returning id", [chat, message]
        ).fetchone()["id"]
    return {
        "visitor": visitor,
        "chat": chat,
        "ids": {"conversation_id": chat, "message_id": message_id},
        "summary": memory["summary"],
        "older": before[:-RECENT_MESSAGES],
        "earlier": [{"role": row["role"], "text": row["text"]} for row in before[-RECENT_MESSAGES:]],
    }


def known_or_new(rows, visitor):
    """Only the database makes ids. A made-up id in a cookie is replaced."""
    known = rows.execute("select id from visitors where id = %s", [visitor]).fetchone()
    return (known or rows.execute("insert into visitors default values returning id").fetchone())["id"]


def title_of(message):
    """The first words of the first message."""
    title = " ".join(message.split())
    if len(title) <= TITLE_LENGTH:
        return title
    return title[:TITLE_LENGTH].rsplit(" ", 1)[0] + "…"


def save_summary(chat, summary, until):
    """"until" is the id of the last message that the summary covers."""
    with database.connect() as connection:
        connection.execute(
            "update conversations set summary = %s, summarized_until = %s where id = %s", [summary, until, chat]
        )


def said_before(conversation_id, message_id):
    """Everything that the visitor wrote in this chat before this message."""
    with database.connect() as connection:
        rows = connection.execute(
            "select text from messages where conversation_id = %s and id < %s and role = 'user' order by id",
            [conversation_id, message_id]
        ).fetchall()
    return "\n".join(text for text, in rows)


def save_answer(ids, text, topic, answered, sources):
    """Save the answer. Return its id and what every step for this message cost."""
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        answer = rows.execute(
            "insert into messages (conversation_id, role, text, topic, answered, sources)"
            " values (%s, 'assistant', %s, %s, %s, %s) returning id",
            [ids["conversation_id"], text, topic, answered, Jsonb(sources)]
        ).fetchone()
        return answer["id"], rows.execute(
            f"select {STEP} from model_calls where message_id = %s order by id", [ids["message_id"]]
        ).fetchall()


def list_chats(visitor):
    """This visitor's chats, newest first."""
    with database.connect() as connection:
        return connection.cursor(row_factory=dict_row).execute(
            "select id, title, last_message_at from conversations where visitor_id = %s order by last_message_at desc",
            [visitor]
        ).fetchall()


def read_chat(visitor, chat):
    """One chat with all messages and its total cost, or None when this visitor has no such chat."""
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        found = rows.execute(
            "select id, title from conversations where id = %s and visitor_id = %s", [chat, visitor]
        ).fetchone()
        if found is None:
            return None
        messages = rows.execute(
            "select id, role, text, answered, sources, created_at from messages where conversation_id = %s order by id",
            [chat]
        ).fetchall()
        steps = rows.execute(
            f"select message_id, {STEP} from model_calls where conversation_id = %s order by id", [chat]
        ).fetchall()
    return {**found, "messages": with_steps(messages, steps), "total": total_of(steps)}


def with_steps(messages, steps):
    """Give each answer its steps. The cost rows point to the visitor's message, which stands before the answer."""
    by_message = defaultdict(list)
    for step in steps:
        by_message[step.pop("message_id")].append(step)
    for question, answer in zip(messages, messages[1:]):
        if answer["role"] == "assistant":
            answer["steps"] = by_message[question["id"]]
    return messages


def total_of(steps):
    return {
        "input_tokens": sum(step["input_tokens"] for step in steps),
        "output_tokens": sum(step["output_tokens"] for step in steps),
        "cost_usd": round(sum(step["cost_usd"] for step in steps), 10),
    }
