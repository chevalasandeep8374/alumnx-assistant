"""Keeps private text out of the logs.

Libraries write into the logs what they work with, such as the link of the jobs portal or a word of a resume.
"""

import logging
from contextlib import contextmanager
from contextvars import ContextVar

private = ContextVar("private", default=False)
make_record = logging.getLogRecordFactory()


@contextmanager
def no_logs():
    """Empty every log message made in here, also those of libraries. The work for other visitors keeps its own."""
    before = private.set(True)
    try:
        yield
    finally:
        private.reset(before)


def _log_record(*arguments, **options):
    record = make_record(*arguments, **options)
    if private.get():
        record.msg, record.args = "Hidden, because it can hold private text", None
        record.exc_info = record.stack_info = None
    return record


logging.setLogRecordFactory(_log_record)  # Python makes every log message of every library with this function
