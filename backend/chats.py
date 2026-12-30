"""Save and read visitors, chats and messages. Every read asks for the visitor, so nobody sees another one's chat."""

from collections import defaultdict

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import database
from settings import RECENT_MESSAGES, TITLE_LENGTH

STEP = "step, model, input_tokens, output_tokens, cost_usd::float8 as cost_usd, ms"


def open_chat(visitor, chat, message, sent_id):
    """Save the visitor's message and return what came before it, or None when this visitor has no such chat.

    A message that was sent before is not saved again. If it has an answer already, that comes back too.
    """
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        saved = rows.execute("select id, conversation_id, text from messages where sent_id = %s", [sent_id]).fetchone()
        if saved:
            chat, message = saved["conversation_id"], saved["text"]
        elif chat is None:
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
        message_id = (saved or rows.execute(
            "insert into messages (conversation_id, role, text, sent_id) values (%s, 'user', %s, %s) returning id",
            [chat, message, sent_id]
        ).fetchone())["id"]
        before = rows.execute(
            "select id, role, text from messages where conversation_id = %s and id > %s and id < %s order by id",
            [chat, memory["summarized_until"], message_id]
        ).fetchall()
        answer = saved_answer(rows, chat, message_id) if saved else {}
    return {
        **answer,
        "visitor": visitor,
        "chat": chat,
        "message": message,
        "ids": {"conversation_id": chat, "message_id": message_id},
        "summary": memory["summary"],
        "older": before[:-RECENT_MESSAGES],
        "earlier": [{"role": row["role"], "text": row["text"]} for row in before[-RECENT_MESSAGES:]],
    }


def saved_answer(rows, chat, message_id):
    """The answer to this message with its costs, or nothing."""
    answer = rows.execute(
        "select id as answer_id, text, answered, sources from messages where answer_to = %s", [message_id]
    ).fetchone()
    return {**answer, **costs_of(rows, chat, message_id)} if answer else {}


def costs_of(rows, chat, message_id):
    """What every step for this message cost, and the total of the chat."""
    steps, total = steps_and_total(rows, chat)
    return {"steps": steps[message_id], "chat_total": total}


def steps_and_total(rows, chat):
    """The steps of a chat, sorted by the visitor's message that they belong to, and what all of them cost."""
    steps = rows.execute(
        f"select message_id, {STEP} from model_calls where conversation_id = %s order by id", [chat]
    ).fetchall()
    by_message = defaultdict(list)
    for step in steps:
        by_message[step.pop("message_id")].append(step)
    return by_message, total_of(steps)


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
    """Save the answer. Return its id and the costs."""
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        answer = rows.execute(
            "insert into messages (conversation_id, role, text, topic, answered, sources, answer_to)"
            " values (%s, 'assistant', %s, %s, %s, %s, %s) returning id as answer_id",
            [ids["conversation_id"], text, topic, answered, Jsonb(sources), ids["message_id"]]
        ).fetchone()
        return {**answer, **costs_of(rows, ids["conversation_id"], ids["message_id"])}


def list_chats(visitor):
    """The visitor, who may be new, and the visitor's chats, newest first."""
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        visitor = known_or_new(rows, visitor)
        return visitor, rows.execute(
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
            "select id, role, text, answered, sources, created_at, sent_id, answer_to from messages"
            " where conversation_id = %s order by id", [chat]
        ).fetchall()
        steps, total = steps_and_total(rows, chat)
    for message in messages:
        if question := message.pop("answer_to"):
            message["steps"] = steps[question]
    return {**found, "messages": messages, "total": total}


def total_of(steps):
    return {
        "input_tokens": sum(step["input_tokens"] for step in steps),
        "output_tokens": sum(step["output_tokens"] for step in steps),
        "cost_usd": round(sum(step["cost_usd"] for step in steps), 10),
    }
