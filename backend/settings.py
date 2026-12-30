"""The one place for models, prices and limits. Importing it also loads backend/.env."""

from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"), interpolate=False)

DECISION_MODEL = "gemini-decision-2"
EMBEDDING_MODEL = "gemini-embedding-2"
WRITING_MODEL = "gemini-3.5-flash-lite"
# Only for the one retry. When a model has reached its daily limit, is overloaded or is too slow, the next takes over.
# After the last one, the writing model does the retry.
STRONG_MODELS = ("gemini-helium", "gemini-3.6-flash", "gemini-4-hydrogen")

# USD per 1 million tokens, from https://aistudio.google.com/docs/pricing.md.txt
# "cached" is the lower price for input that Gemini still remembers from an earlier call.
# The decision and embedding models have no lower price, so theirs equals the input price.
# Gemini 3.6 Flash costs half of this until 31 December 2026. We go live after that.
PRICES_CHECKED = "2026-12-30"
PRICES = {
    DECISION_MODEL: {"input": Decimal("0.10"), "cached": Decimal("0.10"), "output": Decimal("0")},
    EMBEDDING_MODEL: {"input": Decimal("0.20"), "cached": Decimal("0.20"), "output": Decimal("0")},
    WRITING_MODEL: {"input": Decimal("0.30"), "cached": Decimal("0.03"), "output": Decimal("2.50")},
    "gemini-helium": {"input": Decimal("1.50"), "cached": Decimal("0.075"), "output": Decimal("7.50")},
    "gemini-4-hydrogen": {"input": Decimal("1.50"), "cached": Decimal("0.075"), "output": Decimal("7.50")},
    "gemini-3.6-flash": {"input": Decimal("1.50"), "cached": Decimal("0.15"), "output": Decimal("7.50")},
}

VECTOR_SIZE = 768

# From 12 January 2027 these charge extra to remember input. We rarely repeat it, so we tell them not to.
CHARGE_FOR_REMEMBERING = {"gemini-helium", "gemini-4-hydrogen"}

# How much a strong model thinks before it writes. Thinking is billed as output, and without this it thinks more.
STRONG_THINKING = "low"
# The writing model needs more thinking to read the whole Knowledge Base. With "low" it guessed a salary.
LAST_RESORT_THINKING = "medium"

# How long one try may take, and the waits between tries when Gemini is busy.
# Together the waits last just over a minute, so a limit per minute has time to reset.
GEMINI_TIME_LIMIT_SECONDS = 60
GEMINI_WAITS_SECONDS = (2, 4, 8, 16, 32)

# A visitor is waiting, so a strong model gets one try of 25 seconds, and all of them together get 40 seconds.
# In our tests until 30 December 2026, 28 of their 38 answers came within 25 seconds.
STRONG_TIME_LIMIT_SECONDS = 25
ALL_STRONG_TIME_LIMIT_SECONDS = 40
# The writing model says within 5 seconds that it is overloaded, so trying it a few times is quick.
LAST_RESORT_WAITS_SECONDS = (2, 4, 8)

# How long we leave a model alone after its daily limit when Gemini does not say when the limit resets.
DAILY_LIMIT_WAIT_SECONDS = 3600

# Below this confidence in the intent we ask the visitor one short question instead of guessing. In a try with
# 20 messages, every clear one scored 0.92 or more, also in Hinglish and with spelling mistakes, while the unclear
# "help" and "python" scored 0.38 and 0.49. 0.7 is the middle of that gap. Measure again after rewording a question
# in understand.py, because that moves the scores.
CONFIDENCE_LIMIT = 0.7

# The guard. 2000 characters are about 350 words. An answer takes some seconds, so nobody needs 20 of them in
# 10 minutes. An address gets more, because an office or a college can share one.
MAX_MESSAGE_LENGTH = 2000
LIMIT_WINDOW_SECONDS = 600
MESSAGES_PER_VISITOR = 20
MESSAGES_PER_ADDRESS = 60

# Memory: the last messages word by word. A summary covers the older ones.
RECENT_MESSAGES = 6
TITLE_LENGTH = 50

COOKIE_SECONDS = 365 * 24 * 3600

KNOWLEDGE_BASE_URL = (
    "https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/export?format=md"
)
