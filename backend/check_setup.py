"""Say which settings are filled in, then connect once to the database and once to Gemini.

Run from the project root: backend\\.venv\\Scripts\\python backend\\check_setup.py

It never prints a value. Library errors can contain the address, the user or the key,
so only the error's type and our own fixed hints are shown.
"""

import sys
from pathlib import Path

import httpx
import psycopg
from dotenv import dotenv_values

import gemini

ENV_FILE = Path(__file__).with_name(".env")
NEEDED_NOW = ["DATABASE_URL", "GEMINI_API_KEY", "ALUMNX_MCP_URL", "DASHBOARD_PASSWORD", "APP_ENV"]
NEEDED_LATER = ["LIVE_URL"]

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


def check_gemini(api_key):
    try:
        call = gemini.small_call(api_key)
    except httpx.HTTPStatusError as error:
        return False, f"failed (HTTP {error.response.status_code}): check GEMINI_API_KEY"
    except Exception as error:
        return False, f"failed ({type(error).__name__}): check GEMINI_API_KEY and your internet"
    return True, (
        f"connected, {call['model']} answered "
        f"({call['input_tokens']} tokens in, {call['output_tokens']} out, ${call['cost_usd']:.8f}, {call['ms']} ms)"
    )


def run(values):
    """Print the report and return True when everything needed now works."""
    for name in NEEDED_NOW:
        print(f"{name}: {'set' if is_set(values, name) else 'missing'}")
    for name in NEEDED_LATER:
        print(f"{name}: {'set' if is_set(values, name) else 'missing (needed in step 10)'}")

    results = [is_set(values, name) for name in NEEDED_NOW]
    for label, name, check in (
        ("Database", "DATABASE_URL", check_database),
        ("Gemini", "GEMINI_API_KEY", check_gemini),
    ):
        ok, message = check(values[name].strip()) if is_set(values, name) else (False, f"skipped, {name} is missing")
        print(f"{label}: {message}")
        results.append(ok)
    return all(results)


if __name__ == "__main__":
    if not ENV_FILE.exists():
        print("backend/.env does not exist. Values typed into .env.example are not used.")
    sys.exit(0 if run(dotenv_values(ENV_FILE, interpolate=False)) else 1)
