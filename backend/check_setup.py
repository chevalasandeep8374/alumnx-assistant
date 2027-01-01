"""Say which settings are filled in, then connect once to the database and once to Gemini (about 0.00001 USD).

Gemini is only asked with ALLOW_REAL_AI=true. Without it, this costs nothing and the key is not tested.

Run from the project root: backend\\.venv\\Scripts\\python backend\\check_setup.py

It never prints a value. Library errors can contain the address, the user or the key,
so only the error's type and our own fixed hints are shown.
"""

import os
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

import database
import gemini

ENV_FILE = Path(__file__).with_name(".env")
NEEDED_NOW = ["DATABASE_URL", gemini.KEY, gemini.SERVER, "ALUMNX_MCP_URL", "DASHBOARD_PASSWORD", "APP_ENV"]
NEEDED_LATER = ["LIVE_URL"]
STEP = "setup check"
LAST_CALL = """
    select model, input_tokens, output_tokens, cost_usd, ms from model_calls
    where step = %(step)s order by id desc limit 1
"""

DATABASE_HINTS = {
    "password authentication failed": "the password in DATABASE_URL is wrong",
    "tenant or user not found": "the user or region is wrong, copy the Session pooler address again",
    "getaddrinfo failed": "the host was not found, use the Session pooler address and not the direct one",
    "timeout": "no answer in time, check your internet and that the Supabase project is running",
}


def is_set(values, name):
    return bool((values.get(name) or "").strip())


def check_database(url):
    try:
        with psycopg.connect(url, connect_timeout=10, sslmode="require") as connection:
            connection.execute("select 1")
        return True, "connected"
    except Exception as error:
        text = str(error).lower()
        hint = next((hint for sign, hint in DATABASE_HINTS.items() if sign in text), "check DATABASE_URL")
        return False, f"failed ({type(error).__name__}): {hint}"


def check_gemini(key, server):
    os.environ.update({gemini.KEY: key, gemini.SERVER: server})  # gemini.py reads them from here, as it will on Render
    try:
        gemini.generate(STEP, "Answer with one word.", "Hello")
        with database.connect() as connection:
            call = connection.execute(LAST_CALL, {"step": STEP}).fetchone()
    except gemini.NotAllowed:
        return True, "not asked, because ALLOW_REAL_AI is not true. So the key is not tested"
    except gemini.BudgetUsedUp:
        return False, "failed: the key works, but its monthly budget is used up"
    except gemini.GeminiError as error:
        reason = f"HTTP {error.status}" if error.status else "no usable answer"
        return False, f"failed ({reason}): check {gemini.KEY}, {gemini.SERVER} and your internet"
    except (psycopg.Error, KeyError):
        return False, "answered, but the call was not saved: fix the database, then run create_tables.py"
    model, tokens_in, tokens_out, cost, ms = call
    return True, f"connected, {model} answered ({tokens_in} tokens in, {tokens_out} out, ${cost:.8f}, {ms} ms)"


def run(values):
    """Print the report and return True when everything needed now works."""
    for name in NEEDED_NOW:
        print(f"{name}: {'set' if is_set(values, name) else 'missing'}")
    for name in NEEDED_LATER:
        print(f"{name}: {'set' if is_set(values, name) else 'missing (needed in step 10)'}")

    results = [is_set(values, name) for name in NEEDED_NOW]
    for label, names, check in (
        ("Database", ["DATABASE_URL"], check_database),
        ("Gemini", [gemini.KEY, gemini.SERVER], check_gemini),
    ):
        missing = [name for name in names if not is_set(values, name)]
        ok, message = (
            (False, f"skipped, {missing[0]} is missing") if missing else check(*(values[name].strip() for name in names))
        )
        print(f"{label}: {message}")
        results.append(ok)
    return all(results)


if __name__ == "__main__":
    if not ENV_FILE.exists():
        print("backend/.env does not exist. Values typed into .env.example are not used.")
    sys.exit(0 if run(dotenv_values(ENV_FILE, interpolate=False)) else 1)
