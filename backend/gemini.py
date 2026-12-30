"""The only file that talks to Gemini.

Three functions: generate writes, decide labels, embed turns text into numbers for search.
Every call saves one row in model_calls, also when the reply is useless.
Every Gemini problem ends as one GeminiError.
"""

import os
import random
import time
from typing import NamedTuple

import httpx

import database
from settings import (
    DECISION_MODEL,
    EMBEDDING_MODEL,
    GEMINI_TIME_LIMIT_SECONDS,
    GEMINI_WAITS_SECONDS,
    PRICES,
    STRONG_MODEL,
    STRONG_THINKING,
    VECTOR_SIZE,
    WRITING_MODEL,
)

API = "https://generativelanguage.googleapis.com/v1beta"
BUSY = {408, 429, 500, 502, 503, 504}


class GeminiError(Exception):
    """Gemini gave no usable answer. The message never holds the key or any visitor text."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Label(NamedTuple):
    value: str | bool | float
    confidence: float


def generate(step, instructions, text, schema=None, strong=False, conversation_id=None, message_id=None):
    """Return text, or an object of the given pydantic class.

    Instructions and text travel separately, because the text is data and must not give orders.
    """
    model = STRONG_MODEL if strong else WRITING_MODEL
    body = {
        "model": model,
        "store": False,  # Google otherwise keeps the text for up to 55 days
        "system_instruction": instructions,
        "input": text,
    }
    if schema:
        body["response_format"] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema.model_json_schema(),
        }
    if strong:
        # From 12 January 2027 this model charges extra to remember input. We rarely repeat it, so we say no.
        body["cache_control"] = {"mode": "off"}
        body["generation_config"] = {"thinking_level": STRONG_THINKING}

    def read(reply):
        if reply["status"] != "completed":
            raise GeminiError("Gemini did not finish its answer")
        parts = [part for item in reply["steps"] if item["type"] == "model_output" for part in item["content"]]
        answer = "".join(part["text"] for part in parts if part["type"] == "text")
        if not answer.strip():
            raise GeminiError("Gemini sent an empty answer")
        return schema.model_validate_json(answer) if schema else answer

    return _call(step, model, "interactions", body, read, conversation_id, message_id)


def decide(step, text, questions, conversation_id=None, message_id=None):
    """Ask several questions about one text. Return a Label for each question name.

    Questions use the format of the Decisions API. The value is True or False for a yes/no
    question ("noul"), the option for a "choice", and the number for a "score".
    """

    def read(reply):
        return {name: _label(question, reply["answers"][name]) for name, question in questions.items()}

    body = {"model": DECISION_MODEL, "input": text, "questions": questions}
    return _call(step, DECISION_MODEL, "decisions", body, read, conversation_id, message_id)


def embed(step, text, document_title=None, conversation_id=None, message_id=None):
    """Return 768 numbers for one text: a document when it has a title, otherwise a visitor's question."""
    if document_title is None:
        prompt = f"task: search result | query: {text}"
    else:
        prompt = f"title: {document_title or 'none'} | text: {text}"

    def read(reply):
        numbers = reply["embedding"]["values"]
        if len(numbers) != VECTOR_SIZE:
            raise GeminiError(f"Gemini sent {len(numbers)} numbers instead of {VECTOR_SIZE}")
        return numbers

    body = {"content": {"parts": [{"text": prompt}]}, "output_dimensionality": VECTOR_SIZE}
    path = f"models/{EMBEDDING_MODEL}:embedContent"
    return _call(step, EMBEDDING_MODEL, path, body, read, conversation_id, message_id)


def cost_usd(model, input_tokens, cached_tokens, output_tokens):
    """Cached tokens are part of the input tokens, but have their own price."""
    price = PRICES[model]
    total = (
        (input_tokens - cached_tokens) * price["input"]
        + cached_tokens * price["cached"]
        + output_tokens * price["output"]
    )
    return total / 1_000_000


def _label(question, answer):
    value = answer[question["type"]]
    if question["type"] == "noul":
        value = value >= 0.5
    elif question["type"] == "choice" and value not in question["criteria"]:
        raise GeminiError("Gemini chose an option that does not exist")
    return Label(value, float(answer["confidence"]))


def _call(step, model, path, body, read, conversation_id, message_id):
    """Send one request, read the reply, and save the row whatever happens."""
    started = time.perf_counter()
    reply = {}
    try:
        reply = _send(path, body)
        return read(reply)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        # "from None" drops the original error, which can quote the visitor's text.
        raise GeminiError("Gemini's reply could not be read") from None
    finally:
        input_tokens, cached_tokens, output_tokens = _tokens(reply)
        database.save_model_call({
            "conversation_id": conversation_id,
            "message_id": message_id,
            "step": step,
            "model": model,
            "input_tokens": input_tokens,
            "cached_tokens": cached_tokens,
            "output_tokens": output_tokens,
            "cost_usd": cost_usd(model, input_tokens, cached_tokens, output_tokens),
            "ms": round((time.perf_counter() - started) * 1000),
        })


def _send(path, body):
    """Return the reply as a dictionary. Wait and try again while Gemini is busy."""
    for wait in (*GEMINI_WAITS_SECONDS, None):
        try:
            reply = httpx.post(
                f"{API}/{path}",
                headers={"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")},
                json=body,
                timeout=GEMINI_TIME_LIMIT_SECONDS,
            )
        except httpx.TimeoutException:
            raise GeminiError("Gemini took too long") from None
        except httpx.HTTPError:
            raise GeminiError("Gemini could not be reached") from None
        if reply.status_code == 200:
            return dict(reply.json())
        if wait is None or not _is_busy(reply):
            raise GeminiError(f"Gemini refused with HTTP {reply.status_code}", reply.status_code)
        time.sleep(wait + random.random())  # the random part stops many visitors from returning at once


def _is_busy(reply):
    """A daily limit also sends 429, but waiting a minute does not help there."""
    daily_limit = any(sign in reply.text for sign in ("quota_exceeded", "PerDay", "per day"))
    return reply.status_code in BUSY and not daily_limit


def _tokens(reply):
    """Return input, cached and output tokens, or zeros when the reply does not say."""
    usage = reply.get("usage") or reply.get("usageMetadata")
    if not isinstance(usage, dict):
        return 0, 0, 0
    return (
        usage.get("total_input_tokens") or usage.get("promptTokenCount") or 0,
        usage.get("total_cached_tokens") or 0,
        (usage.get("total_output_tokens") or 0) + (usage.get("total_thought_tokens") or 0),
    )
