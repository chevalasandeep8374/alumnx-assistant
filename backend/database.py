"""Opens connections to the database, saves model calls and remembers daily limits."""

import os

import psycopg

import settings  # noqa: F401  (loads backend/.env)


def connect():
    """Open a connection. Used with "with", it commits at the end, or undoes everything after an error."""
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10, sslmode="require")


def save_model_call(row):
    with connect() as connection:
        connection.execute(
            """
            insert into model_calls (conversation_id, message_id, step, model,
                                     input_tokens, cached_tokens, output_tokens, cost_usd, ms)
            values (%(conversation_id)s, %(message_id)s, %(step)s, %(model)s,
                    %(input_tokens)s, %(cached_tokens)s, %(output_tokens)s, %(cost_usd)s, %(ms)s)
            """,
            row,
        )


def save_daily_limit(model, wait_seconds):
    """Remember that Gemini refuses this model until its daily limit resets. A restart does not forget it."""
    with connect() as connection:
        connection.execute(
            """
            insert into daily_limits (model, resets_at) values (%s, now() + %s * interval '1 second')
            on conflict (model) do update set resets_at = excluded.resets_at
            """,
            [model, wait_seconds],
        )


def models_at_daily_limit():
    with connect() as connection:
        return {model for model, in connection.execute("select model from daily_limits where resets_at > now()")}
