"""The only file that talks to Gemini."""

import httpx

API = "https://generativelanguage.googleapis.com/v1beta"


def key_status(api_key):
    """Look up one model with this key and return the HTTP status. It uses no tokens, so it costs nothing."""
    reply = httpx.get(
        f"{API}/models/gemini-3.5-flash-lite",
        headers={"x-goog-api-key": api_key},
        timeout=15,
    )
    return reply.status_code
