"""A made-up Gemini server for the tests. It replaces only the network, so our code and Google's library are real."""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import gemini  # noqa: E402

KEY = "made-up-key"
SETTINGS = {gemini.KEY: KEY, gemini.SERVER: "https://gemini.invalid"}


# For every test that asks the real AI, here or on the live page.
costs_credits = unittest.skipUnless(
    os.environ.get("ALLOW_REAL_AI", "").strip().lower() == "true",
    "It costs Gemini credits. Set ALLOW_REAL_AI=true to run it.",
)


def start(test, answer=None):
    """Replace the server until the test ends. "answer" gets each request and returns the reply."""
    gemini.turns.clear()
    for patch in (
        mock.patch.dict(os.environ, SETTINGS), mock.patch("httpx2.HTTPTransport.handle_request", side_effect=answer)
    ):
        server = patch.start()
        test.addCleanup(patch.stop)
    return server


def http(status=200, body=None, text=None):
    return httpx2.Response(status, text=json.dumps(body) if text is None else text)


def written(text, finish="STOP", **usage):
    """The reply to generateContent."""
    return {
        "candidates": [{"content": {"parts": [{"text": text}], "role": "model"}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100, **usage},
    }


def embedded(size=768):
    return {"embeddings": [{"values": [0.1] * size}], "usageMetadata": {"promptTokenCount": 12}}


def body_of(request):
    return json.loads(request.content)


def instructions_in(request):
    return body_of(request)["systemInstruction"]["parts"][0]["text"]


def text_in(request):
    return body_of(request)["contents"][0]["parts"][0]["text"]
