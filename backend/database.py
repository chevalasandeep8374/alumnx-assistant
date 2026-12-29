"""Opens connections to the database."""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"), interpolate=False)


def connect():
    """Open a connection. Used with "with", it commits at the end, or undoes everything after an error."""
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10, sslmode="require")
