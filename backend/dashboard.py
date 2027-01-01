"""The numbers of the dashboard. Every one is counted by the database at the moment when the page opens.

What the page calls a question is a message from a visitor. "answered" is true or false only for questions about Alumnx.
"""

import string
from collections import defaultdict

from psycopg.rows import dict_row

import chats
import database
from settings import CHATS_LISTED, DAYS_SHOWN, TIME_ZONE

SENTIMENT = "count(*) filter (where rating = '{0}') as {0}"
USAGE = "count(*) as calls, sum(input_tokens) as input_tokens, sum(output_tokens) as output_tokens, sum(cost_usd)::float8 as cost_usd"

# Every query reads only these four, so no chat of our own tests can slip into a number. A resume is read before its chat
# exists, so its cost can still have only a visitor. All other rows without a chat come from loading the Knowledge Base,
# from our own tests or from deleted chats.
REAL = """
    with chats as (select * from conversations where not is_test),
         said as (select messages.* from messages join chats on chats.id = conversation_id),
         rated as (select feedback.*, conversation_id from feedback join said on said.id = message_id),
         calls as (
             select model_calls.*,
                    chats.id is not null or (conversation_id is null and model_calls.visitor_id is not null) as for_visitors
             from model_calls left join chats on chats.id = conversation_id
         )
"""

NUMBERS = f"""
    {REAL}
    select (select count(*) from chats) as chats,
           (select count(*) from said where role = 'user') as questions,
           (select count(*) from said as question where role = 'user'
            and not exists (select from said where answer_to = question.id)) as without_reply,
           (select count(*) from said where answered is not null) as about_alumnx,
           (select count(*) from said where answered) as answered,
           (select coalesce(sum(cost_usd), 0)::float8 from calls where for_visitors) as cost_usd,
           (select coalesce(sum(cost_usd), 0)::float8 from calls where not for_visitors) as other_cost_usd,
           (select coalesce(sum(cost_usd), 0)::float8 from calls) as total_cost_usd
"""
UNANSWERED = f"""
    {REAL}
    select answer.topic, question.text, question.conversation_id as chat_id, question.created_at as asked_at
    from said as answer join said as question on question.id = answer.answer_to
    where answer.answered = false order by question.id desc
"""
TOPICS = f"""
    {REAL}
    select topic, count(*) as questions from said where topic is not null
    group by topic order by topic = 'other', questions desc, topic
"""
RATINGS = f"""
    {REAL}
    select source, {SENTIMENT.format('happy')}, {SENTIMENT.format('neutral')}, {SENTIMENT.format('not_happy')}
    from rated group by source
"""
AGREEMENT = f"""
    {REAL}
    select count(*) as both, count(*) filter (where human.rating = ai.rating) as same
    from rated as human join rated as ai on ai.message_id = human.message_id
    where human.source = 'human' and ai.source = 'ai'
"""
STEPS = f"{REAL} select step, {USAGE} from calls where for_visitors group by step order by cost_usd desc, step"
# A day without any question is a row too, so that the chart shows the gap. "having" gives no row at all before the first one.
DAYS = f"""
    {REAL}, used as (
        select (created_at at time zone %(zone)s)::date as day, {USAGE} from calls where for_visitors group by 1
    ), today as (select (now() at time zone %(zone)s)::date as day),
    first as (select min(day) as day from used having count(*) > 0)
    select shown::date as day, coalesce(calls, 0) as calls, coalesce(input_tokens, 0) as input_tokens,
           coalesce(output_tokens, 0) as output_tokens, coalesce(cost_usd, 0) as cost_usd
    from today, first, generate_series(greatest(first.day, today.day - %(days)s + 1), today.day, interval '1 day') as shown
         left join used on used.day = shown::date
    order by shown
"""
# The main topic of a chat is the one that most answers have, and "other" only when there is nothing else. The two
# sentiments are the newest ones, because they show how the chat ended.
CHATS = f"""
    {REAL}
    select id, title, last_message_at,
           (select count(*) from said where conversation_id = chat.id and role = 'user') as questions,
           (select topic from said where conversation_id = chat.id and topic is not null
            group by topic order by topic = 'other', count(*) desc, max(id) desc limit 1) as topic,
           (select rating from rated where conversation_id = chat.id and source = 'human' order by message_id desc limit 1) as human,
           (select rating from rated where conversation_id = chat.id and source = 'ai' order by message_id desc limit 1) as ai,
           (select coalesce(sum(cost_usd), 0)::float8 from calls where conversation_id = chat.id) as cost_usd
    from chats as chat order by last_message_at desc, id limit %s
"""


def overview():
    """Everything that the first page of the dashboard shows."""
    with database.connect() as connection:
        rows = connection.cursor(row_factory=dict_row)
        numbers = rows.execute(NUMBERS).fetchone()
        ratings = {row.pop("source"): row for row in rows.execute(RATINGS).fetchall()}
        return {
            "numbers": {**numbers, "cost_per_question": per_question(numbers)},
            "unanswered": by_topic(rows.execute(UNANSWERED).fetchall()),
            "topics": rows.execute(TOPICS).fetchall(),
            "sentiment": {"human": ratings.get("human"), "ai": ratings.get("ai"), **rows.execute(AGREEMENT).fetchone()},
            "steps": rows.execute(STEPS).fetchall(),
            "days": rows.execute(DAYS, {"zone": TIME_ZONE, "days": DAYS_SHOWN}).fetchall(),
            "chats": rows.execute(CHATS, [CHATS_LISTED]).fetchall(),
        }


def per_question(numbers):
    return numbers["cost_usd"] / numbers["questions"] if numbers["questions"] else None


def by_topic(unanswered):
    """The questions sorted by topic, the topic with the most questions first. The same words count as one question."""
    topics = defaultdict(dict)
    for question in unanswered:  # newest first, so the newest chat stands for all of them
        topic = question.pop("topic")
        same = topics[topic].setdefault(plain(question["text"]), {**question, "times": 0})
        same["times"] += 1
    groups = [
        {"topic": topic, "times": sum(one["times"] for one in questions.values()),
         "questions": sorted(questions.values(), key=lambda one: -one["times"])}
        for topic, questions in topics.items()
    ]
    return sorted(groups, key=lambda group: -group["times"])


def plain(text):
    """ "Is there a hostel?" and "is there a  hostel" are the same question."""
    return " ".join(text.casefold().split()).strip(string.punctuation + " ")


def read_chat(chat):
    """One chat of any visitor, with the ratings of both kinds. Only for somebody who is logged in."""
    with database.connect() as connection:
        found = connection.execute("select visitor_id from conversations where id = %s", [chat]).fetchone()
        judged = dict(connection.execute(
            "select message_id, rating from feedback join messages on messages.id = message_id"
            " where conversation_id = %s and source = 'ai'", [chat]
        ).fetchall())
    opened = found and chats.read_chat(*found, chat)
    if not opened:
        return None
    messages = [{**message, "ai_rating": judged.get(message["id"])} for message in opened["messages"]]
    return {**opened, "messages": messages}
