"""Save and read visitors, chats and messages. Every read asks for the visitor, so nobody sees another one's chat."""

from collections import defaultdict

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import database
import feedback
from settings import RECENT_MESSAGES, TITLE_LENGTH

STEP = "step, model, input_tokens, output_tokens, cost_usd::float8 as cost_usd, ms"
JOB = ("job_link as link, title, company, place, experience, score, skills_score, experience_score, role_score, city_score,"
       " matched_skills, missing_skills, reason")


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
    if not answer:
        return {}
    return {**answer, "matches": matches_of(rows, chat)[answer["answer_id"]], **costs_of(rows, chat, message_id)}


def matches_of(rows, chat):
    """The jobs that were shown in a chat, sorted by the answer that they belong to."""
    matches = rows.execute(
        f"select message_id, {JOB} from job_matches where message_id in"
        " (select id from messages where conversation_id = %s) order by id", [chat]
    ).fetchall()
    by_message = defaultdict(list)
    for match in matches:
        by_message[match.pop("message_id")].append(match)
    return by_message


def jobs_shown(chat):
    """The links of all jobs that this chat showed before."""
    with database.connect() as connection:
        rows = connection.execute(
            "select job_link from job_matches join messages on messages.id = message_id where conversation_id = %s", [chat]
        ).fetchall()
    return {link for link, in rows}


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


def take_over_costs(visitor, ids):
    """The visitor's resume was read before this chat existed. The first job search after it gets that cost."""
    with database.connect() as connection:
        connection.execute(
            "update model_calls set conversation_id = %(conversation_id)s, message_id = %(message_id)s"
            " where visitor_id = %(visitor)s and message_id is null", {"visitor": visitor, **ids}
        )


def save_answer(ids, text, understood, answered, sources, matches=()):
    """Save the answer and the jobs in it. Return its id and the costs.

    Until the visitor's next message arrives, the mood of the question is the best that the AI knows about the answer.
    """
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        answer = rows.execute(
            "insert into messages (conversation_id, role, text, topic, answered, sources, answer_to)"
            " values (%s, 'assistant', %s, %s, %s, %s, %s) returning id as answer_id",
            [ids["conversation_id"], text, understood.topic, answered, Jsonb(sources), ids["message_id"]]
        ).fetchone()
        feedback.judge(connection, answer["answer_id"], understood)
        rows.executemany(
            """
            insert into job_matches (message_id, job_link, title, company, place, experience, score, skills_score,
                                     experience_score, role_score, city_score, matched_skills, missing_skills, reason)
            values (%(answer_id)s, %(link)s, %(title)s, %(company)s, %(place)s, %(experience)s, %(score)s, %(skills_score)s,
                    %(experience_score)s, %(role_score)s, %(city_score)s, %(matched_skills)s, %(missing_skills)s, %(reason)s)
            """, [{**answer, **match} for match in matches]
        )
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
            "select messages.id, role, text, answered, sources, messages.created_at, sent_id, answer_to, rating from messages"
            " left join feedback on message_id = messages.id and source = 'human'"
            " where conversation_id = %s order by messages.id", [chat]
        ).fetchall()
        steps, total = steps_and_total(rows, chat)
        matches = matches_of(rows, chat)
    for message in messages:
        if question := message.pop("answer_to"):
            message["steps"] = steps[question]
            message["jobs"] = matches[message["id"]]
    return {**found, "messages": messages, "total": total}


def total_of(steps):
    return {
        "input_tokens": sum(step["input_tokens"] for step in steps),
        "output_tokens": sum(step["output_tokens"] for step in steps),
        "cost_usd": round(sum(step["cost_usd"] for step in steps), 10),
    }
