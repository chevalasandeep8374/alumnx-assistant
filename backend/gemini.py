"""The only file that talks to Gemini."""

import time

import httpx

API = "https://generativelanguage.googleapis.com/v1beta"
DECISION_MODEL = "gemini-decision-2"
DECISION_USD_PER_MILLION_INPUT = 0.10


def small_call(api_key):
    """Ask one yes/no question, to prove that a model answers. Return the record of the call."""
    started = time.perf_counter()
    reply = httpx.post(
        f"{API}/decisions",
        headers={"x-goog-api-key": api_key},
        json={
            "model": DECISION_MODEL,
            "input": "Hello",
            "questions": {"is_greeting": {"type": "noul", "instructions": "Is this a greeting?"}},
        },
        timeout=15,
    )
    reply.raise_for_status()
    body = reply.json()
    if "noul" not in body["answers"]["is_greeting"]:
        raise ValueError("Gemini sent no answer")
    tokens = body["usage"]["total_input_tokens"]
    return {
        "step": "setup check",
        "model": DECISION_MODEL,
        "input_tokens": tokens,
        "output_tokens": body["usage"]["total_output_tokens"],
        "cost_usd": tokens * DECISION_USD_PER_MILLION_INPUT / 1_000_000,
        "ms": round((time.perf_counter() - started) * 1000),
    }
