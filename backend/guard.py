"""Refuse a message or a file before it costs anything. Plain code, no AI."""

import threading
import time
from collections import defaultdict

from settings import LIMIT_WINDOW_SECONDS, MESSAGES_PER_ADDRESS, MESSAGES_PER_VISITOR, MAX_MESSAGE_LENGTH

EMPTY = (400, "Please write a message first.")
TOO_LONG = (400, f"Your message is too long. Please use at most {MAX_MESSAGE_LENGTH} characters.")
TOO_MANY = (429, "You sent many messages in a short time. Please wait a few minutes and try again.")

# Visitor or IP address -> the times of its messages and files. Only in memory, so no IP address is ever stored.
sent = defaultdict(list)
lock = threading.Lock()


def clean(message):
    """Remove spaces around the message, and characters that the database cannot save."""
    return message.encode("utf-8", "ignore").decode().replace("\x00", "").strip()


def problem_with(message):
    """Return the status and the text for the visitor, or None when the message is fine."""
    if not message:
        return EMPTY
    return TOO_LONG if len(message) > MAX_MESSAGE_LENGTH else None


def over_limit(visitor, address):
    """Count this message or file, or return the refusal when the visitor or the address sent too many."""
    now = time.monotonic()
    limits = {("address", address): MESSAGES_PER_ADDRESS}
    if visitor:  # a new visitor has no id yet
        limits["visitor", visitor] = MESSAGES_PER_VISITOR
    with lock:
        for sender in list(sent):
            sent[sender] = [moment for moment in sent[sender] if moment > now - LIMIT_WINDOW_SECONDS]
            if not sent[sender]:
                del sent[sender]
        if any(len(sent[sender]) >= most for sender, most in limits.items()):
            return TOO_MANY
        for sender in limits:
            sent[sender].append(now)
    return None
