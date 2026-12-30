"""The one place for models, prices and limits. Importing it also loads backend/.env."""

from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"), interpolate=False)

DECISION_MODEL = "gemini-decision-2"
EMBEDDING_MODEL = "gemini-embedding-2"
WRITING_MODEL = "gemini-3.5-flash-lite"
# Only for the one retry. When a model has reached its daily limit, is overloaded or is too slow, the next takes over.
STRONG_MODELS = ("gemini-helium", "gemini-3.6-flash", "gemini-4-hydrogen", "gemini-3.8-flash")

# USD per 1 million tokens, from https://aistudio.google.com/docs/pricing.md.txt
# "cached" is the lower price for input that Gemini still remembers from an earlier call.
# The decision and embedding models have no lower price, so theirs equals the input price.
# Gemini 3.8 Flash and 3.6 Flash cost half of this until 31 December 2026. We go live after that.
PRICES_CHECKED = "2026-12-30"
PRICES = {
    DECISION_MODEL: {"input": Decimal("0.10"), "cached": Decimal("0.10"), "output": Decimal("0")},
    EMBEDDING_MODEL: {"input": Decimal("0.20"), "cached": Decimal("0.20"), "output": Decimal("0")},
    WRITING_MODEL: {"input": Decimal("0.30"), "cached": Decimal("0.03"), "output": Decimal("2.50")},
    "gemini-helium": {"input": Decimal("1.50"), "cached": Decimal("0.075"), "output": Decimal("7.50")},
    "gemini-4-hydrogen": {"input": Decimal("1.50"), "cached": Decimal("0.075"), "output": Decimal("7.50")},
    "gemini-3.8-flash": {"input": Decimal("1.50"), "cached": Decimal("0.15"), "output": Decimal("7.50")},
    "gemini-3.6-flash": {"input": Decimal("1.50"), "cached": Decimal("0.15"), "output": Decimal("7.50")},
}

VECTOR_SIZE = 768

# From 12 January 2027 these charge extra to remember input. We rarely repeat it, so we tell them not to.
CHARGE_FOR_REMEMBERING = {"gemini-helium", "gemini-4-hydrogen"}

# How much a strong model thinks before it writes. Thinking is billed as output, and without this it thinks more.
STRONG_THINKING = "low"

# How long one try may take, and the waits between tries when Gemini is busy.
# Together the waits last just over a minute, so a limit per minute has time to reset.
GEMINI_TIME_LIMIT_SECONDS = 60
GEMINI_WAITS_SECONDS = (2, 4, 8, 16, 32)

# A strong model gets one try, and the whole retry gets one minute, because a visitor is waiting. On 30 December 2026,
# when Gemini was overloaded, 23 of 32 answers from strong models came within 28 seconds.
STRONG_TIME_LIMIT_SECONDS = 30
RETRY_TIME_LIMIT_SECONDS = 60

# How long we leave a model alone after its daily limit when Gemini does not say when the limit resets.
DAILY_LIMIT_WAIT_SECONDS = 3600

# Below this confidence in the intent we ask the visitor one short question instead of guessing. In a try with
# 20 messages, every clear one scored 0.92 or more, also in Hinglish and with spelling mistakes, while the unclear
# "help" and "python" scored 0.38 and 0.49. 0.7 is the middle of that gap. Measure again after rewording a question
# in understand.py, because that moves the scores.
CONFIDENCE_LIMIT = 0.7

KNOWLEDGE_BASE_URL = (
    "https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/export?format=md"
)
