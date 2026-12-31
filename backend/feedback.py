"""How an answer was received: what the visitor says with a button ("human"), and what the AI reads in the messages ("ai").

Each answer has at most one row of each kind, and neither one ever changes the other.
"""

import database

CHANGE = """
    on conflict (message_id, source)
    do update set rating = excluded.rating, confidence = excluded.confidence, created_at = now()
"""


def rate(visitor, message_id, rating):
    """Save the choice of the visitor, for the first time or again. False: this visitor has no such answer."""
    with database.connect() as connection:
        return connection.execute(
            f"""
            insert into feedback (message_id, source, rating)
            select messages.id, 'human', %s from messages join conversations on conversations.id = conversation_id
            where messages.id = %s and role = 'assistant' and visitor_id = %s
            {CHANGE}
            """, [rating, message_id, visitor]
        ).rowcount == 1


def judge(connection, message_id, understood):
    """Save what the AI thinks about one answer. It comes from the label that every message gets, so it costs nothing."""
    confidence = min(max(understood.sentiment_confidence, 0), 1)  # the model can write 95 instead of 0.95
    connection.execute(
        f"insert into feedback (message_id, source, rating, confidence) values (%s, 'ai', %s, %s) {CHANGE}",
        [message_id, understood.sentiment, confidence]
    )


def judge_last_answer(ids, understood):
    """The visitor's next message shows best how the last answer was received.

    Only the message directly after an answer counts. After a message that got no answer, the visitor may be angry about that.
    """
    with database.connect() as connection:
        before = connection.execute(
            "select id, role from messages where conversation_id = %(conversation_id)s and id < %(message_id)s"
            " order by id desc limit 1", ids
        ).fetchone()
        if before and before[1] == "assistant":
            judge(connection, before[0], understood)
