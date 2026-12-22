"""Thin wrapper around the git command line."""
import os
import re
import subprocess
import tempfile
from pathlib import Path


class GitError(Exception):
    pass


def git(*args, cwd, env=None):
    # Drop GIT_* so an outer hook or worktree can't redirect our commands.
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean.update(env or {})
    proc = subprocess.run(["git", *args], cwd=str(cwd), env=clean, capture_output=True)
    if proc.returncode:
        raise GitError(proc.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
    return proc.stdout.decode("utf-8", errors="replace")


class Repo:
    def __init__(self, path):
        self.root = Path(git("rev-parse", "--show-toplevel", cwd=path).strip())
        self.git_dir = Path(git("rev-parse", "--absolute-git-dir", cwd=path).strip())

    def git(self, *args, **kw):
        return git(*args, cwd=self.root, **kw)

    def commits(self):
        """Yield (sha, parent, message) for ordinary commits, newest first."""
        out = self.git("log", "--min-parents=1", "--max-parents=1",
                       "--format=%H%x00%P%x00%B%x01")
        for record in out.split("\x01"):
            parts = record.strip("\n").split("\x00")
            if len(parts) == 3:
                yield tuple(parts)

    def commit(self, sha):
        """(sha, parent, message) of one ordinary commit, or None."""
        out = self.git("log", "-1", "--format=%H%x00%P%x00%B", sha, "--")
        sha, parent, message = out.rstrip("\n").split("\x00", 2)
        return (sha, parent, message) if len(parent.split()) == 1 else None

    def history(self, limit=5000):
        """Yield (sha, unix time, message, changed paths), newest first, without merges."""
        out = self.git("log", "--no-merges", f"--max-count={limit}", "--no-renames",
                       "--name-only", "-z", "--format=%x01%H%x00%ct%x00%B%x00")
        # A message can hold any character, so only split where a record really starts.
        for record in re.split(r"\x01(?=[0-9a-f]{40,64}\x00\d+\x00)", out)[1:]:
            parts = record.split("\x00")
            if len(parts) > 3:
                yield (parts[0], int(parts[1]), parts[2],
                       [p.lstrip("\n") for p in parts[3:] if p.strip("\n")])

    def changed_files(self, old, new):
        """Return [(status, path)]; a rename shows as a delete plus an add."""
        parts = self.git("diff", "--no-renames", "--name-status", "-z", old, new).split("\x00")
        return list(zip(parts[0::2], parts[1::2]))

    def diff(self, old, new, paths, context=3):
        return self.git("diff", "--no-renames", "--no-ext-diff", "--no-textconv",
                        "--no-color",
                        f"-U{context}", old, new, "--", *paths)

    def changed_lines(self, old, new, path):
        """Line numbers in the old version of path that the change touches."""
        lines = set()
        pattern = r"^@@ -(\d+)(?:,(\d+))? "
        for start, count in re.findall(pattern, self.diff(old, new, [path], 0), re.M):
            # A pure insertion has count 0 and points at the line before it.
            lines.update(range(int(start), int(start) + max(1, int(count or 1))))
        return lines

    def files(self, sha):
        return self.git("ls-tree", "-r", "-z", "--name-only", sha).strip("\x00").split("\x00")

    def show(self, sha, path):
        return self.git("show", f"{sha}:{path}")

    def export(self, sha, dest, paths=None):
        """Write a commit's files to dest without touching the user's checkout.

        `git archive` is no good here: export-ignore often leaves tests out.
        """
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        if paths is not None and not paths:
            return
        with tempfile.TemporaryDirectory() as tmp:
            env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            self.git("read-tree", sha, env=env)
            what = ["-a"] if paths is None else ["--", *paths]
            self.git("checkout-index", "-f", f"--prefix={dest.as_posix()}/", *what, env=env)


def init_workspace(path):
    """Turn path into a fresh repo with one commit, so no history leaks."""
    git("init", "-q", cwd=path)
    git("add", "-A", "-f", cwd=path)
    git("-c", "user.name=coldcase", "-c", "user.email=coldcase@localhost",
        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
        "commit", "-q", "--allow-empty", "-m", "Scene of the crime", cwd=path)
