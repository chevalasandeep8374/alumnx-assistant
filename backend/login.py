"""The login of the dashboard: one password for the Alumnx team, a signed cookie, and a limit on wrong tries."""

import hashlib
import hmac
import os
import threading
import time

from settings import LOGIN_SECONDS, LOGIN_WINDOW_SECONDS, TRIES_FROM_ALL, TRIES_PER_ADDRESS

LOG_IN = (401, "Please log in.")
WRONG = (401, "This password is wrong.")
TOO_MANY = (429, f"Too many wrong passwords. Please wait {LOGIN_WINDOW_SECONDS // 60} minutes and try again.")
NO_PASSWORD = (503, "The dashboard is closed, because it has no password yet. Please add DASHBOARD_PASSWORD.")

# The time and the IP address of every try. Only in memory, so no IP address is ever stored.
tries = []
lock = threading.Lock()


class LoginError(Exception):
    def __init__(self, status, for_visitor):
        super().__init__(for_visitor)
        self.status, self.for_visitor = status, for_visitor


def log_in(typed, address):
    """Return the value for the cookie, or raise a LoginError.

    A try counts before the password is compared, so many tries at the same moment cannot slip through. The right one is
    taken back. The limit for all addresses together also stops somebody who uses a new address for every try.
    """
    ours = password()
    if not ours:
        raise LoginError(*NO_PASSWORD)
    now = time.monotonic()
    this_try = (now, address)
    with lock:
        tries[:] = [one for one in tries if one[0] > now - LOGIN_WINDOW_SECONDS]
        if len(tries) >= TRIES_FROM_ALL or sum(one[1] == address for one in tries) >= TRIES_PER_ADDRESS:
            raise LoginError(*TOO_MANY)
        tries.append(this_try)
    if not hmac.compare_digest(typed.strip().encode("utf-8", "replace"), ours.encode()):
        raise LoginError(*WRONG)
    with lock:
        tries.remove(this_try)
    return signed(int(time.time()) + LOGIN_SECONDS)


def check(cookie):
    """Raise a LoginError when the cookie is not from us or too old."""
    until = cookie.split(".")[0]
    fresh = until.isascii() and until.isdigit() and len(until) < 12 and int(until) > time.time()
    if not (password() and fresh and hmac.compare_digest(cookie.encode("utf-8", "replace"), signed(until).encode())):
        raise LoginError(*LOG_IN)


def signed(until):
    """The end of the login and its signature. Nobody can change the time, because the signature would not fit.

    The key holds the password, so a new password ends every login. It also holds PAGE_SECRET, a long random text, so
    nobody can find the password by trying words on a stolen cookie.
    """
    key = f"{os.environ.get('PAGE_SECRET', '')}|{password()}".encode()
    return f"{until}.{hmac.new(key, f'dashboard until {until}'.encode(), hashlib.sha256).hexdigest()}"


def password():
    return os.environ.get("DASHBOARD_PASSWORD", "").strip()
