"""Opens connections to the database and saves model calls."""

import os

import psycopg

import settings  # noqa: F401  (loads backend/.env)


def connect():
    """Open a connection. Used with "with", it commits at the end, or undoes everything after an error."""
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10, sslmode="require")


def save_model_call(row):
    """Only the cost of a resume has a visitor, because it is read before its chat exists."""
    with connect() as connection:
        connection.execute(
            """
            insert into model_calls (conversation_id, message_id, visitor_id, step, model,
                                     input_tokens, cached_tokens, output_tokens, cost_usd, ms)
            values (%(conversation_id)s, %(message_id)s, %(visitor_id)s, %(step)s, %(model)s,
                    %(input_tokens)s, %(cached_tokens)s, %(output_tokens)s, %(cost_usd)s, %(ms)s)
            """,
            {"visitor_id": None, **row},
        )
