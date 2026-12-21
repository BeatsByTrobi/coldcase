"""The dashboard's password, sessions and login limits."""
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time

from .projects import home

MIN_LENGTH = 10
ROUNDS = 600_000
SESSION_SECONDS = 12 * 3600
WINDOW_SECONDS = 15 * 60


class AuthError(Exception):
    pass


def _hash(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)


def make_record(password, rounds=ROUNDS):
    if len(password) < MIN_LENGTH:
        raise AuthError(f"the password needs at least {MIN_LENGTH} characters")
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "rounds": rounds, "hash": _hash(password, salt, rounds).hex()}


def check(record, password):
    digest = _hash(password, bytes.fromhex(record["salt"]), record["rounds"])
    return hmac.compare_digest(digest, bytes.fromhex(record["hash"]))


def save(record):
    home().mkdir(parents=True, exist_ok=True)
    path = home() / "dashboard.json"
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    # Owner-only from the start (Windows relies on the profile folder instead).
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        json.dump(record, out)
    tmp.replace(path)


def ask_password():
    if not sys.stdin.isatty():
        raise AuthError("no password set. Set COLDCASE_PASSWORD, or run "
                        "`coldcase dashboard --set-password` in a terminal")
    first = getpass.getpass(f"New dashboard password ({MIN_LENGTH}+ characters): ")
    if getpass.getpass("Type it again: ") != first:
        raise AuthError("the passwords don't match")
    record = make_record(first)
    save(record)
    return record


def load_record():
    """COLDCASE_PASSWORD wins, then the saved password, then ask for one."""
    if os.environ.get("COLDCASE_PASSWORD"):
        return make_record(os.environ["COLDCASE_PASSWORD"])
    try:
        return json.loads((home() / "dashboard.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ask_password()
    except (OSError, ValueError):
        raise AuthError("the saved password is unreadable. Run "
                        "`coldcase dashboard --set-password`")


class Guard:
    """Sessions live in memory, so restarting the server logs everyone out."""

    def __init__(self, record, per_client=5, overall=50, clock=time.monotonic):
        self.record, self.per_client, self.overall = record, per_client, overall
        self.clock = clock
        self.sessions = {}  # token: expiry
        self.failures = []  # (time, client)
        self.lock = threading.Lock()

    def login(self, password, client):
        """Return (token, None) or (None, reason)."""
        # One at a time: parallel guesses can't dodge the limit or hog the CPU.
        with self.lock:
            now = self.clock()
            self.failures = [f for f in self.failures if now - f[0] < WINDOW_SECONDS]
            mine = sum(c == client for _, c in self.failures)
            if mine >= self.per_client or len(self.failures) >= self.overall:
                return None, "Too many attempts. Wait 15 minutes."
            if not check(self.record, password):
                self.failures.append((now, client))
                return None, "Wrong password."
            self.failures = [f for f in self.failures if f[1] != client]
            self.sessions = {t: e for t, e in self.sessions.items() if e > now}
            token = secrets.token_urlsafe(32)
            self.sessions[token] = now + SESSION_SECONDS
            return token, None

    def valid(self, token):
        return self.sessions.get(token, 0) > self.clock()

    def logout(self, token):
        self.sessions.pop(token, None)
