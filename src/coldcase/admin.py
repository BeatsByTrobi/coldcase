"""The dashboard's account and admin pages, and what their forms do."""
import hashlib
from html import escape
from pathlib import Path
from urllib.parse import urlencode

from .auth import MIN_LENGTH, AuthError
from .cases import Store
from .github import NEW_TOKEN, WEB, GitHubError
from .gitrepo import GitError, Repo

DONE = {"added": "Account added.", "saved": "Changes saved.", "removed": "Account removed.",
        "password": "Password changed. Anyone using the old one was logged out.",
        "linked": "GitHub is linked.",
        "unlinked": "GitHub is unlinked. Delete the token on GitHub too if you're done with it."}


def current(yes):
    return ' aria-current="true"' if yes else ""


def key(path):
    """A short name for a project in a form."""
    return hashlib.sha256(str(path).encode("utf-8", errors="replace")).hexdigest()[:12]


def note(query, error):
    if error:
        error = error[:1].upper() + error[1:]
        return f'<p class="note bad" role="alert">{escape(error)}</p>'
    done = DONE.get(query.get("done", ""))
    return f'<p class="note" role="status">{escape(done)}</p>' if done else ""


def head(title, here=""):
    tabs = "".join(f'<a href="{path}"{current(path == here)}>{label}</a>'
                   for path, label in (("/admin", "Accounts"), ("/admin/github", "GitHub")))
    tabs = f'<div class="tabs" role="navigation" aria-label="Admin">{tabs}</div>' if here else ""
    return f'<div class="head"><h1>{escape(title)}</h1></div>{tabs}'


def field(label, name, kind="text", value="", complete="off"):
    return (f'<label class="field">{label}<input type="{kind}" name="{name}" '
            f'value="{escape(value)}" autocomplete="{complete}" autocapitalize="none" '
            f'spellcheck="false" required></label>')


def access_fields(server, role, chosen):
    """`chosen` is None for every project, or the paths that are ticked."""
    roles = "".join(f'<option value="{r}"{" selected" if r == role else ""}>{text}</option>'
                    for r, text in (("member", "Member, sees the projects below"),
                                    ("admin", "Admin, sees and manages everything")))
    boxes = "".join(
        f'<label class="check"><input type="checkbox" name="project" value="{key(path)}"'
        f'{" checked" if chosen and path in chosen else ""}>{escape(Path(path).name)} '
        f"<span>{escape(path)}</span></label>" for path in server.projects())
    return (f'<label class="field">Role<select name="role">{roles}</select></label>'
            '<fieldset><legend>Projects</legend><label class="check">'
            f'<input type="checkbox" name="every" value="1"{" checked" if chosen is None else ""}>'
            f"Every project, including ones added later</label>{boxes}</fieldset>")


def read_access(server, form):
    ticked = set(form.get("project", []))
    chosen = [path for path in server.projects() if key(path) in ticked]
    return form.get("role", ["member"])[0], None if form.get("every") else chosen


def describe(user):
    if user.admin or user.projects is None:
        return "Every project"
    names = ", ".join(Path(p).name for p in user.projects)
    return names or "No projects yet"


# Pages return (title, body, refresh), or None for "not found".

def people(server, me, query, error):
    rows = "".join(
        f'<a class="row" href="/admin/user?{urlencode({"name": u.name})}">'
        f'<span class="title">{escape(u.name)}{" (you)" if u.name == me.name else ""}</span>'
        f'<span class="dim">{"Admin" if u.admin else "Member"}</span>'
        f'<span class="dim">{escape(describe(u))}</span></a>' for u in server.guard.accounts.all())
    body = (head("Admin", "/admin") + note(query, error)
            + '<div class="people"><div class="row labels"><span>Username</span>'
              f"<span>Role</span><span>Can see</span></div>{rows}</div>"
              '<section class="block"><h2>Add an account</h2>'
              "<p>They can change the password after logging in</p>"
              '<form class="fields" method="post" action="/admin/add">'
            + field("Username", "username", value=query.get("username", "") if error else "")
            + field(f"Password, at least {MIN_LENGTH} characters", "password", "password",
                    complete="new-password")
            + access_fields(server, "member", [])
            + '<button class="button main">Add account</button></form></section>')
    return "Admin", body, False


def person(server, me, query, error):
    user = server.guard.accounts.get(query.get("name", ""))
    if not user:
        return None
    hidden = f'<input type="hidden" name="name" value="{escape(user.name)}">'
    body = ('<a class="back" href="/admin">All accounts</a>' + head(user.name) + note(query, error)
            + f'<form class="fields block" method="post" action="/admin/access">{hidden}'
            + access_fields(server, "admin" if user.admin else "member", user.projects)
            + '<button class="button main">Save access</button></form>'
              '<section class="block"><h2>Set a new password</h2>'
              "<p>This logs them out everywhere</p>"
              f'<form class="fields" method="post" action="/admin/password">{hidden}'
            + field(f"New password, at least {MIN_LENGTH} characters", "password", "password",
                    complete="new-password")
            + '<div><button class="button">Set password</button></div></form></section>')
    if user.name != me.name:
        body += ('<section class="block"><h2>Remove this account</h2>'
                 "<p>They can no longer log in. Cases and projects are kept.</p>"
                 f'<form class="fields" method="post" action="/admin/remove">{hidden}'
                 '<label class="check"><input type="checkbox" required>'
                 f"Yes, remove {escape(user.name)}</label>"
                 '<div><button class="button danger">Remove account</button></div>'
                 "</form></section>")
    return user.name, body, False


def account(server, me, query, error):
    body = (head("Your account") + note(query, error)
            + f'<p class="dim">Logged in as {escape(me.name)}</p>'
              '<section class="block"><h2>Change your password</h2>'
              '<form class="fields" method="post" action="/account">'
            + field("Current password", "old", "password", complete="current-password")
            + field(f"New password, at least {MIN_LENGTH} characters", "new", "password",
                    complete="new-password")
            + field("New password again", "again", "password", complete="new-password")
            + '<button class="button main">Change password</button></form></section>')
    return "Your account", body, False


def count_cases(folder):
    try:
        return len(Store(Repo(folder)).cases)
    except (GitError, OSError, ValueError, KeyError):
        return 0


def repo_row(github, name, private):
    folder, job = github.folder(name), github.jobs.get(name)
    added = folder.exists()
    state = ""
    if job == "":
        state = "Updating" if added else "Downloading"
    elif job:
        state = job
    elif added:
        count = count_cases(folder)
        state = f'{count} case{"" if count == 1 else "s"}' if count else "Added, not scanned yet"
    button = "" if job == "" else (
        '<form method="post" action="/admin/github/fetch">'
        f'<input type="hidden" name="repo" value="{escape(name)}">'
        f'<button class="button">{"Update" if added else "Add"}</button></form>')
    return (f'<div class="row"><span><span class="title">{escape(name)}</span><br>'
            f'<span class="dim">{escape(state)}</span></span>'
            f'<span class="where">{"Private" if private else "Public"}</span>{button}</div>')


def github_page(server, me, query, error):
    github = server.github
    link = github.link()
    top = head("Admin", "/admin/github")
    if not link:
        new = f"{NEW_TOKEN}?{urlencode({'name': 'Coldcase', 'contents': 'read'})}"
        return "GitHub", (
            top + note(query, error) + '<section><h2 class="title">Link GitHub</h2>'
            '<p class="dim">Browse your repositories here and add them to Coldcase</p>'
            '<ol class="dim"><li>Open '
            f'<a class="link" href="{escape(new)}" target="_blank" rel="noreferrer">'
            "GitHub's new token page</a></li>"
            "<li>Choose the repositories, with read-only access to Contents</li>"
            "<li>Create the token and paste it here</li></ol>"
            '<form class="fields block" method="post" action="/admin/github/link">'
            + field("Token", "token", "password")
            + '<button class="button main">Link GitHub</button></form></section>'), False
    search = query.get("q", "").strip()
    try:
        repos = github.repos()
    except GitHubError as err:
        repos, error = [], error or str(err)
    # Added ones first, then whatever GitHub lists.
    shown = [r for r in repos if search.casefold() in r[0].casefold()]
    shown.sort(key=lambda r: not (github.folder(r[0]).exists() or r[0] in github.jobs))
    rows = "".join(repo_row(github, *r) for r in shown[:50])
    if not rows:
        rows = '<p class="empty">No repositories found</p>'
    elif len(shown) > 50:
        rows += f'<p class="empty">Showing 50 of {len(shown)}. Search to find the rest.</p>'
    waiting = [github.folder(name) for name, _ in shown[:50]
               if github.folder(name).exists() and not count_cases(github.folder(name))]
    steps = "".join(f'<pre class="steps">cd "{escape(str(folder))}"\ncoldcase scan</pre>'
                    for folder in waiting)
    if steps:
        steps = ('<section class="block"><h2>Find cases in what you added</h2>'
                 "<p>Scanning runs the project's own code, so it only starts from a terminal. "
                 "Install the project's dependencies first, and only scan code you trust.</p>"
                 f"{steps}</section>")
    return "GitHub", (
        top + note(query, error)
        + '<form class="find" method="get" action="/admin/github">'
          f'<input type="search" name="q" value="{escape(search)}" aria-label="Find a repository" '
          'placeholder="Find a repository"><button class="button">Find</button></form>'
          f'<div class="repos">{rows}</div>{steps}'
          '<section class="block"><h2>Linked account</h2>'
          f'<p>Linked to <a class="link" href="{WEB}/{escape(link["login"])}" target="_blank" '
          f'rel="noreferrer">{escape(link["login"])}</a>. Repositories you added stay here if you '
          'unlink.</p><form class="fields" method="post" action="/admin/github/unlink">'
          '<div><button class="button danger">Unlink GitHub</button></div></form></section>'
    ), github.busy()


PAGES = {"/admin": people, "/admin/user": person, "/account": account,
         "/admin/github": github_page}


# Actions return where to go next. Their errors are shown on the page they came from.

def first(form, name):
    return form.get(name, [""])[0]


def add(server, me, form, client):
    role, chosen = read_access(server, form)
    server.guard.accounts.add(first(form, "username"), first(form, "password"), role, chosen)
    return "/admin?done=added"


def back_to(form, done):
    return "/admin/user?" + urlencode({"name": first(form, "name"), "done": done})


def access(server, me, form, client):
    role, chosen = read_access(server, form)
    if first(form, "name") == me.name and role != "admin":
        raise AuthError("another admin has to change your role")
    server.guard.accounts.set_access(first(form, "name"), role, chosen)
    return back_to(form, "saved")


def password(server, me, form, client):
    server.guard.accounts.set_password(first(form, "name"), first(form, "password"))
    return back_to(form, "password")


def remove(server, me, form, client):
    if first(form, "name") == me.name:
        raise AuthError("another admin has to remove your account")
    server.guard.accounts.remove(first(form, "name"))
    return "/admin?done=removed"


def own_password(server, me, form, client):
    if first(form, "new") != first(form, "again"):
        raise AuthError("the new passwords don't match")
    _, reason = server.guard.verify(me.name, first(form, "old"), client)
    if reason:
        raise AuthError("that isn't your current password" if "Wrong" in reason else reason)
    server.guard.accounts.set_password(me.name, first(form, "new"))
    return "/login"


def link_github(server, me, form, client):
    server.github.connect(first(form, "token"))
    return "/admin/github?done=linked"


def unlink_github(server, me, form, client):
    server.github.disconnect()
    return "/admin/github?done=unlinked"


def fetch(server, me, form, client):
    server.github.fetch(first(form, "repo"))
    return "/admin/github"


ACTIONS = {"/admin/add": ("/admin", add), "/admin/access": ("/admin/user", access),
           "/admin/password": ("/admin/user", password), "/admin/remove": ("/admin/user", remove),
           "/account": ("/account", own_password),
           "/admin/github/link": ("/admin/github", link_github),
           "/admin/github/unlink": ("/admin/github", unlink_github),
           "/admin/github/fetch": ("/admin/github", fetch)}
