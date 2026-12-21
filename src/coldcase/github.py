"""Link a GitHub account, to download its repositories into Coldcase.

Nothing here runs a repository's code. Scanning does, so that stays a command
someone types in a terminal.
"""
import base64
import json
import re
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import projects
from .gitrepo import GitError, git

API = "https://api.github.com"
WEB = "https://github.com"
NEW_TOKEN = WEB + "/settings/personal-access-tokens/new"
PAGES = 5  # of 100 repositories


class GitHubError(Exception):
    pass


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Python would send the token along to wherever it was redirected."""

    def redirect_request(self, *args):
        return None


def api(path, token):
    request = urllib.request.Request(API + path, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "User-Agent": "coldcase"})
    try:
        with urllib.request.build_opener(_NoRedirects).open(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        if err.code == 401:
            raise GitHubError("GitHub doesn't accept that token. It may be mistyped or expired.")
        raise GitHubError(f"GitHub answered with an error ({err.code}). Try again later.")
    except (OSError, ValueError):
        raise GitHubError("Couldn't reach GitHub. Check the connection and try again.")


class GitHub:
    def __init__(self):
        self.path = projects.home() / "github.json"
        self.lock = threading.Lock()
        self.jobs = {}  # repository: "" while downloading, or what went wrong
        self.cache = (0, None, [])  # time, token, repositories

    def link(self):
        """{"login", "token"}, or None."""
        try:
            link = json.loads(self.path.read_text(encoding="utf-8"))
            return link if link["login"] and link["token"] else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def connect(self, token):
        token = token.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{20,255}", token):
            raise GitHubError("That doesn't look like a GitHub token.")
        projects.write_private(self.path, {"login": api("/user", token)["login"], "token": token})

    def disconnect(self):
        self.path.unlink(missing_ok=True)

    def repos(self):
        """[(owner/name, is private)], most recently pushed first."""
        link = self.link()
        if not link:
            return []
        when, token, found = self.cache
        if token == link["token"] and time.monotonic() - when < 60:
            return found
        found = []
        for number in range(1, PAGES + 1):
            batch = api(f"/user/repos?per_page=100&sort=pushed&page={number}", link["token"])
            found += [(r["full_name"], bool(r["private"])) for r in batch]
            if len(batch) < 100:
                break
        self.cache = (time.monotonic(), link["token"], found)
        return found

    def folder(self, name):
        """Where a repository is kept. The name comes from a form, so check it."""
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*/(?!\.{1,2}$)[A-Za-z0-9._-]+", name):
            raise GitHubError("That isn't a repository name.")
        return projects.home() / "github" / name

    def busy(self):
        return "" in self.jobs.values()

    def fetch(self, name):
        """Download a repository, or update it, in the background."""
        folder, link = self.folder(name), self.link()
        if not link:
            raise GitHubError("Link GitHub first.")
        with self.lock:
            if self.jobs.get(name) == "":
                return
            self.jobs[name] = ""
        threading.Thread(target=self._fetch, args=(name, folder, link["token"]),
                         daemon=True).start()

    def _fetch(self, name, folder, token):
        problem = "Something went wrong."
        try:
            basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            # Passed this way the token is in no command line and no saved config.
            env = {"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "1",
                   "GIT_CONFIG_KEY_0": f"http.{WEB}/.extraHeader",
                   "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}"}
            if folder.exists():
                git("pull", "--ff-only", "--quiet", cwd=folder, env=env)
            else:
                folder.parent.mkdir(parents=True, exist_ok=True)
                tmp = tempfile.mkdtemp(prefix=".new-", dir=folder.parent)
                try:
                    git("clone", "--quiet", "--", f"{WEB}/{name}.git", "repo", cwd=tmp, env=env)
                    (Path(tmp) / "repo").replace(folder)
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
            projects.remember(folder.resolve())
            problem = None
        except GitError:
            problem = ("Couldn't update it. Your copy may have changes of its own."
                       if folder.exists() else
                       "Couldn't download it. Check that the token may read its contents.")
        except OSError as err:
            problem = f"Couldn't save it: {err.strerror}"
        finally:
            with self.lock:
                if problem is None:
                    del self.jobs[name]
                else:
                    self.jobs[name] = problem
