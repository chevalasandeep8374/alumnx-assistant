"""The only file that talks to Gemini. It uses the key and the server that Alumnx gave us for the Talent Hunt.

generate writes a text or fills fixed fields, embed turns text into numbers for search, budget asks what is left.
Every call to a model saves one row in model_calls, also when the reply is useless.
Every Gemini problem ends as one GeminiError. An Unavailable one also holds the words for the visitor.
Every call costs credits, so only the live app on Render may call the real server. See may_call.
"""

import json
import os
import random
import threading
import time
from collections import deque
from functools import lru_cache
from urllib.parse import urlsplit

import httpx2
from google import genai
from google.genai import errors, types

import database
from settings import (
    EMBEDDING_MODEL,
    GEMINI_TIME_LIMIT_SECONDS,
    GEMINI_WAITS_SECONDS,
    LONGEST_WAIT_FOR_A_TURN_SECONDS,
    LONGEST_WAIT_WHILE_LOADING_SECONDS,
    MAX_REPLY_TOKENS,
    MAX_REQUEST_BYTES,
    MODEL,
    PRICES,
    REQUESTS_PER_MINUTE,
    THINKING,
    VECTOR_SIZE,
)

KEY = "GEMINI_FDE_TALENT_HUNT_KEY"
SERVER = "GEMINI_BASE_URL"  # without it, the key would go to Google, which does not know it
BUSY = {408, 500, 502, 503, 504}
MINUTE = 61  # one second more than a minute, because our clock and theirs differ a little

turns = deque()  # when each request of the last minute was sent, for the whole app
lock = threading.Lock()


class GeminiError(Exception):
    """Gemini gave no usable answer. The message never holds the key or any visitor text."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Unavailable(GeminiError):
    """Gemini cannot answer now, for example with a 502. So nobody knows yet whether the answer exists."""

    for_visitor = "The AI service does not answer at the moment. Please try again in a minute."


class TooManyRequests(Unavailable):
    for_visitor = "Many questions are coming in at the moment. Please try again in a minute."


class NotAllowed(Unavailable):
    """Nothing was sent, so nothing was paid and no cost row is saved."""

    for_visitor = (
        "Real AI calls are switched off on this computer, so this message cost nothing. To switch them on, set "
        "ALLOW_REAL_AI=true in backend/.env."
    )


class BudgetUsedUp(Unavailable):
    for_visitor = "The monthly budget for AI answers is used up. It starts again on the 1st."


def generate(step, instructions, text, schema=None, thinking=THINKING, **ids):
    """Return text, or an object of the given pydantic class. 

    The ids say who gets the cost: conversation_id with message_id, or visitor_id when there is no chat yet.

    Instructions and text travel separately, because the text is data and must not give orders.
    """
    fixed_fields = {
        "response_mime_type": "application/json", "response_json_schema": schema.model_json_schema()
    } if schema else {}
    config = types.GenerateContentConfig(
        system_instruction=instructions,
        thinking_config=types.ThinkingConfig(thinking_level=thinking),
        max_output_tokens=MAX_REPLY_TOKENS,
        **fixed_fields,
    )
    if len(json.dumps([instructions, text])) > MAX_REQUEST_BYTES:
        raise GeminiError("The request is too large")

    def send(client):
        return client.models.generate_content(model=MODEL, contents=text, config=config)

    def read(reply):
        if reply.candidates[0].finish_reason != types.FinishReason.STOP:
            raise GeminiError("Gemini did not finish its answer")
        if not (reply.text or "").strip():
            raise GeminiError("Gemini sent an empty answer")
        return schema.model_validate_json(reply.text) if schema else reply.text

    return _call(step, MODEL, send, read, ids, LONGEST_WAIT_FOR_A_TURN_SECONDS)


def embed(step, text, document_title=None, **ids):
    """Return 768 numbers for one text: a document when it has a title, otherwise a visitor's question."""
    if document_title is None:
        prompt = f"task: search result | query: {text}"
    else:
        prompt = f"title: {document_title or 'none'} | text: {text}"
    config = types.EmbedContentConfig(output_dimensionality=VECTOR_SIZE)

    def send(client):
        return client.models.embed_content(model=EMBEDDING_MODEL, contents=prompt, config=config)

    def read(reply):
        numbers = reply.embeddings[0].values
        if len(numbers) != VECTOR_SIZE:
            raise GeminiError(f"Gemini sent {len(numbers)} numbers instead of {VECTOR_SIZE}")
        return numbers

    patience = LONGEST_WAIT_FOR_A_TURN_SECONDS if document_title is None else LONGEST_WAIT_WHILE_LOADING_SECONDS
    return _call(step, EMBEDDING_MODEL, send, read, ids, patience)


def budget():
    """Return what Alumnx says about our budget this month. It costs nothing."""
    key, server = _settings()
    try:
        reply = httpx2.get(
            f"{server.rstrip('/')}/v1/usage", headers={"Authorization": f"Bearer {key}"},
            timeout=GEMINI_TIME_LIMIT_SECONDS,
        )
        if reply.status_code != 200:
            raise GeminiError(f"The server refused with HTTP {reply.status_code}", reply.status_code)
        return reply.json()
    except (httpx2.HTTPError, ValueError) as error:
        raise GeminiError(f"The server gave no usable answer ({type(error).__name__})") from None


def may_call():
    """Whether a call may leave this computer. Render sets RENDER=true by itself, so the live app needs no new setting.

    Everywhere else the owner must set ALLOW_REAL_AI=true. A made-up server costs nothing, so the tests need no permission:
    an address that ends with ".invalid" can never exist on the internet.
    """
    host = urlsplit(os.environ.get(SERVER, "").strip()).hostname or ""
    return host.endswith(".invalid") or any(os.environ.get(name, "").strip().lower() == "true" for name in ("RENDER", "ALLOW_REAL_AI"))


def cost_usd(model, input_tokens, cached_tokens, output_tokens):
    """Cached tokens are part of the input tokens, but have their own price."""
    price = PRICES[model]
    total = (
        (input_tokens - cached_tokens) * price["input"]
        + cached_tokens * price["cached"]
        + output_tokens * price["output"]
    )
    return total / 1_000_000


def _call(step, model, send, read, ids, patience):
    """Send one request, read the reply, and save the row whatever happens."""
    if not may_call():
        raise NotAllowed("Real AI calls are switched off. Set ALLOW_REAL_AI=true to allow them")
    started = time.perf_counter()
    reply = None
    try:
        reply = _send(send, patience)
        return read(reply)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        # "from None" drops the original error, which can quote the visitor's text.
        raise GeminiError("Gemini's reply could not be read") from None
    finally:
        input_tokens, cached_tokens, output_tokens = _tokens(reply)
        database.save_model_call({
            "conversation_id": None,
            "message_id": None,
            **ids,
            "step": step,
            "model": model,
            "input_tokens": input_tokens,
            "cached_tokens": cached_tokens,
            "output_tokens": output_tokens,
            "cost_usd": cost_usd(model, input_tokens, cached_tokens, output_tokens),
            "ms": round((time.perf_counter() - started) * 1000),
        })


def _send(send, patience):
    """Return the reply. Wait and try again while the server is busy or the connection breaks."""
    for wait in (*GEMINI_WAITS_SECONDS, None):
        client = _client(*_settings())
        _wait_for_a_turn(patience)
        try:
            return send(client)
        except errors.APIError as error:
            problem = _problem(error)
        except httpx2.TimeoutException:
            problem, wait = Unavailable("Gemini took too long"), None  # the visitor has waited long enough
        except httpx2.HTTPError as error:
            problem = Unavailable(f"Gemini could not be reached, {type(error).__name__}")
        # Raised out here, so that it does not carry the original error, which can quote private text.
        if wait is None or not isinstance(problem, Unavailable) or isinstance(problem, BudgetUsedUp):
            raise problem
        time.sleep(wait + random.random())  # the random part stops many visitors from returning at once


def _problem(error):
    """Translate an error of the server. Both of its limits send 429, and only the text tells which one it is."""
    if error.code == 429:
        used_up = "budget" in str(error.details).lower()
        return BudgetUsedUp("The monthly budget is used up", 429) if used_up else TooManyRequests("Too many requests", 429)
    if error.code in BUSY:
        return Unavailable(f"Gemini is busy, HTTP {error.code}", error.code)
    return GeminiError(f"Gemini refused with HTTP {error.code}", error.code)


def _wait_for_a_turn(patience):
    """Alumnx allows 30 requests a minute. Every request of the whole app passes here, so we stay below that."""
    started = time.monotonic()
    while True:
        with lock:
            now = time.monotonic()
            while turns and turns[0] <= now - MINUTE:
                turns.popleft()
            if len(turns) < REQUESTS_PER_MINUTE:
                turns.append(now)
                return
            wait = turns[0] + MINUTE - now
        if now + wait - started > patience:
            raise TooManyRequests("Too many requests, so this one was not sent")
        time.sleep(wait)


def _settings():
    key, server = (os.environ.get(name, "").strip() for name in (KEY, SERVER))
    if not (key and server):
        raise GeminiError(f"{KEY} or {SERVER} is missing in backend/.env")
    return key, server


@lru_cache(maxsize=1)
def _client(key, server):
    """One client for all calls. Without retry options it sends every request only once, so only we decide to wait."""
    return genai.Client(
        api_key=key, http_options=types.HttpOptions(base_url=server, timeout=GEMINI_TIME_LIMIT_SECONDS * 1000)
    )


def _tokens(reply):
    """Return input, cached and output tokens, or zeros when the reply does not say. Thinking counts as output."""
    usage = getattr(reply, "usage_metadata", None)
    return (
        getattr(usage, "prompt_token_count", None) or 0,
        getattr(usage, "cached_content_token_count", None) or 0,
        (getattr(usage, "candidates_token_count", None) or 0) + (getattr(usage, "thoughts_token_count", None) or 0),
    )
