"""Create the tables that are missing. Safe to run twice.

Run from the project root: backend\\.venv\\Scripts\\python backend\\create_tables.py
"""

import os
import sys
from pathlib import Path

import psycopg

import database
from check_setup import check_database

SCHEMA = Path(__file__).with_name("schema.sql")
TABLES = """
    select relname, relrowsecurity from pg_class
    where relnamespace = 'public'::regnamespace and relkind = 'r' order by relname
"""


def create_tables(connection):
    connection.execute(SCHEMA.read_text(encoding="utf-8"))


def main():
    ok, message = check_database(os.environ.get("DATABASE_URL", ""))
    if not ok:
        print(f"Database: {message}")
        return 1
    try:
        with database.connect() as connection:
            create_tables(connection)
            tables = connection.execute(TABLES).fetchall()
    except psycopg.Error as error:
        print(f"Nothing was changed. The database said: {error.diag.message_primary or type(error).__name__}")
        return 1
    for name, protected in tables:
        print(f"{name}: ready, row level security {'on' if protected else 'OFF'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
