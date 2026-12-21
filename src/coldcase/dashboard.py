"""A self-hosted web view of your cases, with accounts.

No JavaScript, and nothing here runs project code or changes a case. Answers to
unsolved cases are never sent to the browser, or searched.
"""
import socket
import ssl
import sys
from html import escape
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import admin, explore
from .auth import AuthError
from .cases import PAR_MINUTES, Store
from .github import GitHub, GitHubError
from .gitrepo import GitError, Repo
from .progress import CLOSED, LEVELS, rank, share_card
from .web import HEADERS, PUBLIC, page

STATUSES = {"new": "New", "open": "On the case", "solved": "Solved", "revealed": "Gave up"}
# Sidebar name, page title and the statuses each one covers.
VIEWS = {"": ("All cases", "All cases", tuple(STATUSES)),
         "unsolved": ("Open", "Open cases", ("new", "open")),
         "solved": ("Solved", "Solved cases", ("solved",)),
         "revealed": ("Gave up", "Given up", ("revealed",))}
FILTERS = ("q", "status", "level", "project")
# Always the same, so it says nothing about the answer behind it.
BAR = '<span class="bar" role="img" aria-label="Hidden until closed"></span>'
SEARCH_ICON = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
               'stroke-width="1.5" stroke-linecap="round" aria-hidden="true">'
               '<circle cx="11" cy="11" r="7"/><path d="m16 16 5 5"/></svg>')
LOOPBACK = {"127.0.0.1", "::1", "localhost"}

def login_page(error=""):
    note = f'<p class="bad" role="alert">{escape(error)}</p>' if error else ""
    return page("Log in", '<main class="login"><div class="tab">Confidential</div>'
                '<form class="folder" method="post" action="/login">'
                '<h1>Coldcase</h1><p>Log in with your dashboard password</p>' + note +
                '<label>Username<input name="username" autocomplete="username" autocapitalize="none" '
                'spellcheck="false" required autofocus></label>'
                '<label>Password<input type="password" name="password" '
                'autocomplete="current-password" required></label><button>Log in</button></form></main>')


def load_cases(projects, user):
    """[(project number, repo, case number, case)], freshly read each time."""
    found = []
    for index, path in enumerate(projects):
        if not user.may_see(path):
            continue
        try:
            repo = Repo(path)
            found += [(index, repo, int(n), c) for n, c in Store(repo).cases.items()]
        except (GitError, OSError, ValueError, KeyError):
            continue  # moved, deleted or damaged: show the others
    return found


def haystack(repo, case):
    """Only what an unsolved case already shows."""
    words = [repo.root.name, case["title"], case["brief"], *case["suspects"], *case["targets"]]
    if case["status"] in CLOSED:
        words += [case["message"], *case["source"], case.get("debrief", "")]
    return " ".join(words).casefold()


def pips(case):
    level = case["difficulty"]
    dots = "".join('<span>&#9679;</span>' if n <= level else '<span class="off">&#9675;</span>'
                   for n in range(1, 4))
    return f'<span class="pips" aria-label="{LEVELS[level]}">{dots}</span>'


def status_text(case):
    label = STATUSES[case["status"]]
    if case["status"] == "solved":
        label += f", {case['score']} pts"
    return f'<span class="status {escape(case["status"])}">{escape(label)}</span>'


def culprit(case):
    if case["status"] not in CLOSED:
        return BAR
    more = len(case["source"]) - 1
    return f'<code>{escape(Path(case["source"][0]).name)}</code>' + (f" +{more}" if more else "")


def select(cases, query, ignore=""):
    """The cases that match every filter, except the one named in `ignore`."""
    want = {name: "" if name == ignore else query.get(name, "") for name in FILTERS}
    statuses = VIEWS[want["status"]][2] if want["status"] in VIEWS else (want["status"],)
    words = want["q"].casefold().split()
    return [(i, repo, n, c) for i, repo, n, c in cases
            if c["status"] in statuses
            and want["level"] in ("", LEVELS[c["difficulty"]])
            and want["project"] in ("", str(i))
            and all(w in haystack(repo, c) for w in words)]


def sidebar(cases, user, query=None, here=""):
    """Search and filters. Each count is what you get by clicking that link.

    `query` is None away from the case list, and `here` names the current page.
    """
    listing, query = query is not None, query or {}

    def group(heading, name, choices):
        pool = select(cases, query, ignore=name)
        links = ""
        for value, label in choices:
            wanted = {k: query[k] for k in FILTERS if query.get(k)}
            wanted[name] = value
            wanted = {k: v for k, v in wanted.items() if v}
            current = admin.current(listing and query.get(name, "") == value)
            links += (f'<a href="/{escape("?" + urlencode(wanted)) if wanted else ""}"{current}>'
                      f"<span>{escape(label)}</span>"
                      f"<span>{len(select(pool, {name: value}))}</span></a>")
        title = f"<h2>{heading}</h2>" if heading else ""
        return f"{title}<div>{links}</div>"

    def link(path, label):
        return f'<a href="{path}"{admin.current(path == here)}>{label}</a>'

    names = sorted({(str(i), repo.root.name) for i, repo, *_ in cases}, key=lambda p: p[1])
    kept = "".join(f'<input type="hidden" name="{k}" value="{escape(query[k])}">'
                   for k in FILTERS[1:] if query.get(k))
    return (f'<div class="side{"" if listing else " reading"}"><a class="brand" href="/">'
            '<img src="/icon.svg" width="24" height="24" alt="">Coldcase</a>'
            '<form class="search" action="/" method="get" role="search">'
            f'<input type="search" name="q" value="{escape(query.get("q", "").strip())}" '
            f'aria-label="Search cases" placeholder="Search">{kept}'
            f'<button aria-label="Search">{SEARCH_ICON}</button></form><nav aria-label="Cases">'
            + group("Status", "status", [(v, view[0]) for v, view in VIEWS.items()])
            + group("Projects", "project", [("", "All projects"), *names])
            + group("Difficulty", "level", [("", "Any difficulty"),
                                            *((v, v.capitalize()) for v in LEVELS.values())])
            + "<h2>Archive</h2><div>"
            + "".join(f'<a href="{path}"{admin.current(path == here)}>{label}</a>'
                      for path, label in explore.LINKS)
            + f'</div></nav><div class="out">{link("/admin", "Admin") if user.admin else ""}'
              f'{link("/account", "Account")}'
              '<form method="post" action="/logout"><button>Log out</button></form></div></div>')


def index_page(cases, query, user):
    shown = select(cases, query)
    solved = [c for *_, c in cases if c["status"] == "solved"]
    points = sum(c["score"] for c in solved)
    many = len({i for i, *_ in cases}) > 1

    rows = "".join(
        f'<a class="row" href="/case?{urlencode({"p": i, "n": n})}">'
        f'<span class="num">{n:03d}</span><span class="title">{escape(c["title"])}</span>'
        f'<span class="brief">{escape(c["brief"])}</span>'
        + (f'<span class="where">{escape(repo.root.name)}</span>' if many else "")
        + f'<span class="culprit">{culprit(c)}</span>{pips(c)}{status_text(c)}</a>'
        for i, repo, n, c in shown)
    if not cases and not user.admin:
        body = '<p class="empty">No cases yet. An admin can give you access to a project.</p>'
    elif not cases:
        body = '<p class="empty">No cases yet. Run <code>coldcase scan</code> in a project.</p>'
    elif not shown:
        body = '<p class="empty">No cases match. <a href="/">Show all cases</a></p>'
    else:
        body = (f'<div class="{"many" if many else ""}"><div class="row labels">'
                '<span>No.</span><span>Case</span><span class="brief">Report</span>'
                + ("<span>Project</span>" if many else "")
                + f"<span>Culprit</span><span>Level</span><span>Status</span></div>{rows}</div>")
    total = f'{len(cases)} case{"" if len(cases) == 1 else "s"}'
    if any(query.get(name) for name in FILTERS):
        total = f"{len(shown)} of {total}"
    title = VIEWS.get(query.get("status", ""), ("", "Cases"))[1]
    head = (f'<div class="head"><h1>{title}</h1><p class="dim">{total}, {len(solved)} solved, '
            f'{points} point{"" if points == 1 else "s"}, rank {rank(points)}</p></div>')
    return page(title, head + body, sidebar(cases, user, query))


def items(values):
    return "".join(f"<div>{escape(v)}</div>" for v in values)


def diff_html(text):
    kinds = {"+": "add", "-": "del", "@": "hunk"}
    lines = (f'<span class="{"" if line[:3] in ("+++", "---") else kinds.get(line[:1], "")}">'
             f"{escape(line)}</span>"
             for line in text.splitlines())
    return '<pre class="diff">' + "\n".join(lines) + "</pre>"


def case_page(index, repo, number, case, cases, user):
    closed = case["status"] in CLOSED
    note = f'<dt>Note</dt><dd>{escape(case["note"])}</dd>' if case.get("note") else ""
    debrief = (f'<dt>Debrief</dt><dd>{escape(case["debrief"])}</dd>'
               if closed and case.get("debrief") else "")
    body = ('<a class="back" href="/">All cases</a><article class="file">'
            f'<div class="tab">Case {number:03d}, {escape(repo.root.name)}</div>'
            f'<div class="folder"><div class="sheet"><h1>{escape(case["title"])}</h1>'
            f'<div class="facts">{status_text(case)}<span>{pips(case)} '
            f'{LEVELS[case["difficulty"]].capitalize()}</span>'
            f'<span>Par {PAR_MINUTES[case["difficulty"]]} min</span></div>'
            f'<dl><dt>Report</dt><dd>{escape(case["brief"])}</dd>{note}'
            f'<dt>Failing tests</dt><dd>{items(case["targets"])}</dd>'
            f'<dt>Suspects</dt><dd>{items(case["suspects"])}</dd>'
            f'<dt>Culprit</dt><dd>{items(case["source"]) if closed else BAR}</dd>'
            f"{debrief}</dl></div></div></article>")
    if closed:
        try:
            diff = diff_html(repo.diff(case["parent"], case["sha"], case["source"]))
        except GitError:
            diff = '<p class="dim">That commit is no longer in the repository.</p>'
        if case["status"] == "solved":
            body += (f'<p class="next"><a class="link" href="/card?p={index}&amp;n={number}" '
                     "download>Save a share card</a> with your result and no code on it</p>")
        body += (f'<section class="fix"><h2>Original fix <span class="num type">'
                 f'{escape(case["sha"][:12])}</span></h2>'
                 f'<pre>{escape(case["message"])}</pre>{diff}</section>')
    else:
        how = f"coldcase open {number}" if case["status"] == "new" else "coldcase solve"
        does = "Start this case" if case["status"] == "new" else "Hand in your fix"
        body += f'<p class="next">{does} from your terminal with <code>{how}</code></p>'
    return page(case["title"], body, sidebar(cases, user))


class Handler(BaseHTTPRequestHandler):
    server_version = "coldcase"
    sys_version = ""
    timeout = 15  # drop clients that stall

    def log_message(self, *args):
        pass

    def send(self, status, body="", kind="text/html", headers=()):
        data = body.encode("utf-8", errors="replace")
        self.send_response(status)
        for name, value in {**HEADERS, "Content-Type": f"{kind}; charset=utf-8",
                            "Content-Length": str(len(data))}.items():
            self.send_header(name, value)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def redirect(self, where, *headers):
        self.send(303, headers=[("Location", where), *headers])

    def trusted_host(self):
        """Stops DNS rebinding: a strange site pointing its name at us."""
        try:
            name = urlsplit("//" + self.headers.get("Host", "")).hostname
        except ValueError:
            return False
        return self.server.hosts is None or name in self.server.hosts

    @property
    def cookie_name(self):
        return "__Host-coldcase" if self.server.secure else "coldcase"

    def token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == self.cookie_name:
                return value
        return ""

    def cookie(self, value, age):
        jar = cookies.SimpleCookie()
        jar[self.cookie_name] = value
        morsel = jar[self.cookie_name]
        morsel.update({"path": "/", "max-age": age, "httponly": True, "samesite": "Strict"})
        if self.server.secure:
            morsel["secure"] = True
        return ("Set-Cookie", morsel.OutputString())

    def do_GET(self):
        if not self.trusted_host():
            return self.send(421, "Unknown host name. See --allow-host.", "text/plain")
        url = urlsplit(self.path)
        if url.path in PUBLIC:  # nothing private in these
            return self.send(200, *PUBLIC[url.path])
        user = self.server.guard.user(self.token())
        if not user:
            if url.path == "/login":
                return self.send(200, login_page())
            return self.redirect("/login")
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path in admin.PAGES:
            return self.show(user, url.path, query)
        cases = load_cases(self.server.projects(), user)
        if url.path == "/":
            return self.send(200, index_page(cases, query, user))
        if url.path in ("/case", "/card"):
            for index, repo, number, case in cases:
                if (str(index), str(number)) != (query.get("p"), query.get("n")):
                    continue
                if url.path == "/case":
                    return self.send(200, case_page(index, repo, number, case, cases, user))
                if case["status"] == "solved":
                    return self.send(200, share_card(case), "image/svg+xml", [
                        ("Content-Disposition", f'attachment; filename="case-{number:04d}.svg"')])
        if url.path in explore.PAGES:
            title, body = explore.PAGES[url.path](cases, self.repos(user), query)
            return self.send(200, page(title, body, sidebar(cases, user, here=url.path)))
        return self.not_found(cases, user)

    def repos(self, user):
        """[(project number, repo)] this person may see, with cases or not."""
        found = []
        for index, path in enumerate(self.server.projects()):
            if user.may_see(path):
                try:
                    found.append((index, Repo(path)))
                except (GitError, OSError):
                    continue
        return found

    def not_found(self, cases, user):
        return self.send(404, page(
            "Not found", '<h1>Not found</h1><p class="empty"><a href="/">Show all cases</a></p>',
            sidebar(cases, user)))

    def show(self, user, path, query, error=""):
        """An account or admin page. Members can't tell admin pages exist."""
        cases = load_cases(self.server.projects(), user)
        screen = admin.PAGES[path]
        found = screen(self.server, user, query, error) if user.admin or path == "/account" else None
        if found is None:
            return self.not_found(cases, user)
        title, body, refresh = found
        here = "/account" if path == "/account" else "/admin"
        return self.send(400 if error else 200,
                         page(title, body, sidebar(cases, user, here=here), refresh))

    do_HEAD = do_GET

    def do_POST(self):
        if not self.trusted_host():
            return self.send(421, "Unknown host name. See --allow-host.", "text/plain")
        # Browsers always say where a form came from. Refuse other sites.
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self.send(403, "Cross-site request refused.", "text/plain")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        user = self.server.guard.user(self.token())
        if not 0 <= length <= (65536 if user else 4096):
            return self.send(413, "Too large.", "text/plain")
        form = parse_qs(self.rfile.read(length).decode("utf-8", errors="replace"))
        if self.path == "/logout":
            self.server.guard.logout(self.token())
            return self.redirect("/login", self.cookie("", 0))
        if self.path == "/login":
            token, error = self.server.guard.login(
                form.get("username", [""])[0], form.get("password", [""])[0],
                self.client_address[0])
            if token:
                return self.redirect("/", self.cookie(token, 12 * 3600))
            return self.send(401, login_page(error))
        if not user:
            return self.redirect("/login")
        action = admin.ACTIONS.get(self.path)
        if not action or not (user.admin or self.path == "/account"):
            return self.send(404, "Not found.", "text/plain")
        back, act = action
        try:
            where = act(self.server, user, form, self.client_address[0])
        except (AuthError, GitHubError) as err:
            return self.show(user, back, {k: v[0] for k, v in form.items()}, str(err))
        except OSError as err:
            return self.show(user, back, {k: v[0] for k, v in form.items()},
                             f"Couldn't save that: {err.strerror}")
        return self.redirect(where)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let another program share our port.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, address, guard, projects, hosts, secure):
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        self.guard, self.projects, self.hosts, self.secure = guard, projects, hosts, secure
        self.github = GitHub()
        super().__init__(address, Handler)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError, ssl.SSLError,
                                              socket.timeout)):
            super().handle_error(request, client_address)


def create(guard, projects, host="127.0.0.1", port=8420, cert=None, key=None,
           allow_hosts=(), behind_proxy=False, allow_http=False):
    """Build the server. Raises ValueError for settings that would be unsafe."""
    local = host in LOOPBACK
    if not (local or cert or behind_proxy or allow_http):
        raise ValueError("other computers could read your password over plain HTTP.\n"
                         "Add --cert and --key, or --behind-proxy if something in front "
                         "of Coldcase handles HTTPS.")
    if bool(cert) != bool(key):
        raise ValueError("--cert and --key go together")
    everywhere = host in ("0.0.0.0", "::")
    names = {h.lower() for h in allow_hosts}
    if local:
        names |= LOOPBACK
    elif not everywhere:
        names.add(host.lower())
    elif not names:
        raise ValueError("say which name you will browse to with --allow-host, "
                         "for example --allow-host myserver.lan")
    server = Server((host, port), guard, projects, names, bool(cert or behind_proxy))
    if cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        try:
            context.load_cert_chain(Path(cert), Path(key))
        except (OSError, ssl.SSLError) as err:
            server.server_close()
            raise ValueError(f"couldn't load the certificate: {err}")
        # Handshake in the request's own thread, so a slow client can't block others.
        server.socket = context.wrap_socket(server.socket, server_side=True,
                                            do_handshake_on_connect=False)
    return server
