"""The one place for models, prices and limits. Importing it also loads backend/.env."""

from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"), interpolate=False)

# One model for every step that reads or writes. The saved vectors only fit this embedding model.
MODEL = "gemini-3.1-flash-lite"
EMBEDDING_MODEL = "gemini-embedding-2"

# USD per 1 million tokens, from https://aistudio.google.com/docs/pricing.md
# "cached" is the lower price for input that Gemini still remembers from an earlier call.
# The embedding model has no lower price, so its own equals the input price.
PRICES_CHECKED = "2026-12-30"
PRICES = {
    MODEL: {"input": Decimal("0.25"), "cached": Decimal("0.025"), "output": Decimal("1.50")},
    EMBEDDING_MODEL: {"input": Decimal("0.20"), "cached": Decimal("0.20"), "output": Decimal("0")},
}

VECTOR_SIZE = 768

# How much the model thinks before it writes: minimal, low, medium or high. Thinking is billed as output.
# Only the retry reads the whole Knowledge Base, so only the retry thinks more. On 8 questions, low, medium and high
# were all right. Medium used at most 749 reply tokens, high up to 1,723.
THINKING = "minimal"
RETRY_THINKING = "medium"

# The limits of our key from Alumnx: 4,096 reply tokens with the thinking, 200 KB a request, 30 requests a minute.
# We stay a little below the last two. The minute is counted in this process, so run only one backend at a time.
MAX_REPLY_TOKENS = 4096
MAX_REQUEST_BYTES = 190_000
REQUESTS_PER_MINUTE = 28
# How long a request may wait for its turn. After that the visitor reads that many questions are coming in.
LONGEST_WAIT_FOR_A_TURN_SECONDS = 30
LONGEST_WAIT_WHILE_LOADING_SECONDS = 300  # nobody waits while the Knowledge Base is loaded

# How long one try may take, and the waits between tries while the server is busy. Every try counts for the limit
# per minute, so there are few of them.
GEMINI_TIME_LIMIT_SECONDS = 60
GEMINI_WAITS_SECONDS = (3, 10, 20)

# The jobs portal answers in less than a second, 50 jobs as fast as 10. Its own order is rough, so we take many.
# One try may take 15 seconds. A failed one is repeated once, after a short wait.
JOBS_PER_SEARCH = 50
JOBS_TIME_LIMIT_SECONDS = 15
JOBS_WAIT_SECONDS = 1
JOB_PAGE_SECONDS = 8
MAX_JOB_LENGTH = 6000  # characters of one job. The longest of 206 jobs had 3,345 on 31 December 2026

# Matching. Plain code first orders all found jobs by the few facts of the search. For the best ones the model reads what
# they need, once per job and for all visitors, a few at a time so that no reply gets too long.
JOBS_TO_READ = 15
JOBS_PER_READING = 8
JOBS_SHOWN = 5

# The guard. 2000 characters are about 350 words. An answer takes some seconds, so nobody needs 20 of them in
# 10 minutes. An address gets more, because an office or a college can share one.
MAX_MESSAGE_LENGTH = 2000
LIMIT_WINDOW_SECONDS = 600
MESSAGES_PER_VISITOR = 20
MESSAGES_PER_ADDRESS = 60

# A resume. The unpacked size stops a small file that would fill the memory, and the length keeps one request small
# and cheap: 30,000 characters are about 10 full pages, or 0.002 USD.
MAX_RESUME_BYTES = 5 * 1024 * 1024
MAX_UNPACKED_BYTES = 10_000_000
MAX_PDF_PAGE_PARTS = 300_000  # drawing orders and their values. A normal page has some thousands
MAX_RESUME_PAGES = 20
MAX_RESUME_LENGTH = 30_000
MAX_SKILLS = 30
MAX_ROLES = 3

# Memory: the last messages word by word. A summary covers the older ones.
RECENT_MESSAGES = 6
# A very long chat is summarized in parts of this many characters, so that no request gets too large.
SUMMARY_PART_LENGTH = 15_000
TITLE_LENGTH = 50

COOKIE_SECONDS = 365 * 24 * 3600

# The dashboard. After 5 wrong passwords an address has to wait. The second limit counts all addresses together. It is
# higher, because it also keeps out the team for some minutes. Whoever is logged in already stays in.
LOGIN_SECONDS = 12 * 3600
LOGIN_WINDOW_SECONDS = 900
TRIES_PER_ADDRESS = 5
TRIES_FROM_ALL = 30
TIME_ZONE = "Asia/Kolkata"  # a day of the dashboard is a day in India
DAYS_SHOWN = 30
CHATS_LISTED = 100

KNOWLEDGE_BASE_URL = (
    "https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/export?format=md"
)
