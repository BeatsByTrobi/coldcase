"""The dashboard's accounts, sessions and login limits."""
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time

from .projects import home, write_private

MIN_LENGTH = 10
ROUNDS = 600_000
SESSION_SECONDS = 12 * 3600
WINDOW_SECONDS = 15 * 60
FIRST_ADMIN = "admin"
ROLES = ("member", "admin")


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


class User:
    def __init__(self, name, record):
        self.name, self.record = name, record
        self.admin = record["role"] == "admin"
        self.projects = record["projects"]  # None means every project

    def may_see(self, path):
        return self.admin or self.projects is None or str(path) in self.projects


class Accounts:
    """Users in ~/.coldcase/dashboard.json, re-read when something else changes it."""

    def __init__(self, path=None, rounds=ROUNDS):
        self.path = path or home() / "dashboard.json"
        self.rounds = rounds
        self.lock = threading.RLock()
        self.seen, self.users = None, {}
        self.refresh()

    def refresh(self):
        with self.lock:
            try:
                info = self.path.stat()
            except FileNotFoundError:
                self.seen, self.users = None, {}
                return
            seen = (info.st_mtime_ns, info.st_size, info.st_ino)
            if seen == self.seen:
                return
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if "hash" in data:  # from when there was one shared password
                    data = {"users": {FIRST_ADMIN: {**data, "role": "admin", "projects": None}}}
                self.users = data["users"]
            except (OSError, ValueError, KeyError, TypeError):
                raise AuthError(f"the saved accounts are unreadable: {self.path}")
            self.seen = seen

    def get(self, name):
        self.refresh()
        record = self.users.get(name)
        return User(name, record) if record else None

    def all(self):
        self.refresh()
        return [User(name, record) for name, record in sorted(self.users.items())]

    def _save(self, users):
        if not any(u["role"] == "admin" for u in users.values()):
            raise AuthError("there has to be at least one admin")
        write_private(self.path, {"users": users})
        self.refresh()

    def _existing(self, name):
        self.refresh()
        if name not in self.users:
            raise AuthError(f"there is no account called {name}")
        return self.users[name]

    def add(self, name, password, role="member", projects=()):
        name = name.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,31}", name):
            raise AuthError("usernames use letters, numbers, dots, dashes and underscores, "
                            "up to 32 characters")
        if role not in ROLES:
            raise AuthError("unknown role")
        record = make_record(password, self.rounds)
        with self.lock:
            self.refresh()
            if name in self.users:
                raise AuthError(f"{name} is already taken")
            projects = None if projects is None else list(projects)
            self._save({**self.users, name: {**record, "role": role, "projects": projects}})

    def set_password(self, name, password):
        record = make_record(password, self.rounds)
        with self.lock:
            self._save({**self.users, name: {**self._existing(name), **record}})

    def set_access(self, name, role, projects):
        if role not in ROLES:
            raise AuthError("unknown role")
        with self.lock:
            projects = None if projects is None else list(projects)
            self._save({**self.users, name: {**self._existing(name), "role": role,
                                             "projects": projects}})

    def remove(self, name):
        with self.lock:
            self._existing(name)
            self._save({n: u for n, u in self.users.items() if n != name})

    def reset_first_admin(self, password):
        """Whoever controls the computer can always get back in."""
        with self.lock:
            self.refresh()
            record = {**make_record(password, self.rounds), "role": "admin", "projects": None}
            self._save({**self.users, FIRST_ADMIN: record})


def ask_password(accounts, name=FIRST_ADMIN):
    if name != FIRST_ADMIN and not accounts.get(name):
        raise AuthError(f"there is no account called {name}")
    if not sys.stdin.isatty():
        raise AuthError("no password set. Set COLDCASE_PASSWORD, or run "
                        "`coldcase dashboard --set-password` in a terminal")
    first = getpass.getpass(f"New password for {name} ({MIN_LENGTH}+ characters): ")
    if getpass.getpass("Type it again: ") != first:
        raise AuthError("the passwords don't match")
    if name == FIRST_ADMIN:
        accounts.reset_first_admin(first)
    else:
        accounts.set_password(name, first)


def open_accounts():
    """The saved accounts, making sure that someone can log in.

    COLDCASE_PASSWORD, if set, is the password of the account called admin.
    """
    accounts = Accounts()
    password = os.environ.get("COLDCASE_PASSWORD")
    if password:
        admin = accounts.get(FIRST_ADMIN)
        if not (admin and admin.admin and check(admin.record, password)):
            accounts.reset_first_admin(password)
    elif not accounts.users:
        ask_password(accounts)
    return accounts


class Guard:
    """Sessions live in memory, so restarting the server logs everyone out."""

    def __init__(self, accounts, per_client=5, overall=50, clock=time.monotonic):
        self.accounts, self.per_client, self.overall = accounts, per_client, overall
        self.clock = clock
        self.sessions = {}  # token: (expiry, username, password hash)
        self.failures = []  # (time, client)
        self.lock = threading.Lock()
        # Checked for unknown names, so they take as long as a wrong password.
        self.nobody = make_record(secrets.token_hex(16), accounts.rounds)

    def verify(self, name, password, client):
        """Return (user, None) or (None, reason)."""
        # One at a time: parallel guesses can't dodge the limit or hog the CPU.
        with self.lock:
            now = self.clock()
            self.failures = [f for f in self.failures if now - f[0] < WINDOW_SECONDS]
            mine = sum(c == client for _, c in self.failures)
            if mine >= self.per_client or len(self.failures) >= self.overall:
                return None, "Too many attempts. Wait 15 minutes."
            user = self.accounts.get(name.strip().lower())
            if not check(user.record if user else self.nobody, password) or not user:
                self.failures.append((now, client))
                return None, "Wrong username or password."
            return user, None

    def login(self, name, password, client):
        """Return (token, None) or (None, reason)."""
        user, reason = self.verify(name, password, client)
        return (None, reason) if reason else (self.start(user), None)

    def start(self, user):
        now = self.clock()
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {t: s for t, s in self.sessions.items() if s[0] > now}
            self.sessions[token] = (now + SESSION_SECONDS, user.name, user.record["hash"])
        return token

    def user(self, token):
        """Who is logged in. Removing someone or changing their password ends it."""
        expiry, name, digest = self.sessions.get(token, (0, "", ""))
        if expiry <= self.clock():
            return None
        user = self.accounts.get(name)
        return user if user and user.record["hash"] == digest else None

    def logout(self, token):
        self.sessions.pop(token, None)
