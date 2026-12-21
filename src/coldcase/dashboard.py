"""A self-hosted, read-only web view of your cases.

No JavaScript, no outside requests and nothing that runs project code. Answers
to unsolved cases are never sent to the browser, or searched.
"""
import json
import socket
import ssl
import sys
from html import escape
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .cases import PAR_MINUTES, Store
from .gitrepo import GitError, Repo

LEVELS = {1: "easy", 2: "medium", 3: "hard"}
STATUSES = {"new": "new", "open": "on the case", "solved": "solved", "revealed": "gave up"}
RANKS = [(2000, "Legend"), (800, "Chief Inspector"), (300, "Inspector"),
         (100, "Detective"), (0, "Rookie")]
LOOPBACK = {"127.0.0.1", "::1", "localhost"}

HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; form-action 'self'; "
                               "img-src 'self'; manifest-src 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

CSS = """

:root{color-scheme:dark;--bg:#0f1012;--card:#16181b;--line:rgba(232,232,230,.09);
--text:#e8e8e6;--dim:#9b9b96;--muted:#6e6e69;--accent:#d9a441;--ok:#8fbf8a;--bad:#d88478}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
a{color:inherit;text-decoration:none}
a:hover{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
header{display:flex;align-items:center;justify-content:space-between;padding:14px 24px;border-bottom:1px solid var(--line)}
.brand{font-weight:500;font-size:16px}
main{max-width:920px;margin:0 auto;padding:32px 24px}
.summary{display:flex;flex-wrap:wrap;gap:6px 24px;color:var(--dim);margin:0 0 24px}
.summary b{color:var(--text);font-weight:500}
form.search{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}
input,select,button{background:var(--card);color:var(--text);border:1px solid var(--line);
border-radius:8px;padding:8px 12px;font:inherit}
input[type=search]{flex:1;min-width:240px}
button{cursor:pointer}
button:hover{border-color:var(--dim)}
.list{border-top:1px solid var(--line)}
.row{display:grid;grid-template-columns:4.5rem 1fr 6.5rem 8.5rem;gap:16px;align-items:baseline;
padding:14px 4px;border-bottom:1px solid var(--line)}
.row:hover{background:rgba(232,232,230,.025)}
.row .title{font-weight:500}
.meta{display:block;color:var(--dim);font-size:13px}
.num,.pips,.mono{font-family:ui-monospace,"SF Mono",Menlo,Consolas,monospace;font-size:13px}
.num{color:var(--dim)}
.pips{color:var(--accent);letter-spacing:.12em}
.pips .off{color:var(--muted)}
.status{font-size:13px;color:var(--dim)}
.status.solved{color:var(--ok)}
.status.open{color:var(--accent)}
.status.revealed{color:var(--muted)}
.dim{color:var(--dim)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 24px;margin-bottom:16px}
h1{font-size:20px;font-weight:500;margin:6px 0 4px}
h3{margin:20px 0 6px;font-size:13px;font-weight:500;color:var(--dim)}
ul{margin:0;padding-left:20px}
code,pre{font:13px/1.5 ui-monospace,"SF Mono",Menlo,Consolas,monospace}
pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0}
.add{color:var(--ok)}.del{color:var(--bad)}.hunk{color:var(--muted)}
.login{max-width:340px;margin:14vh auto}
.login input,.login button{width:100%;margin-top:10px}
"""

# Lets browsers install the dashboard as an app with its own window and icon.
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="512" height="512">'
        '<rect width="64" height="64" rx="14" fill="#0f1012"/><circle cx="27" cy="27" r="14" '
        'fill="none" stroke="#56d4dd" stroke-width="5"/><path d="M37.5 37.5 50 50" '
        'stroke="#79c0ff" stroke-width="7" stroke-linecap="round"/></svg>')
MANIFEST = json.dumps({
    "name": "Coldcase", "short_name": "Coldcase", "start_url": "/", "display": "standalone",
    "background_color": "#0f1012", "theme_color": "#0f1012",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]})
PUBLIC = {"/style.css": (CSS, "text/css"), "/icon.svg": (ICON, "image/svg+xml"),
          "/manifest.webmanifest": (MANIFEST, "application/manifest+json")}


def page(title, body, logged_in=True):
    out = ('<form method="post" action="/logout"><button>Log out</button></form>'
           if logged_in else "")
    head = f'<header><a class="brand" href="/">Coldcase</a>{out}</header>' if logged_in else ""
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)} - Coldcase</title><link rel="stylesheet" href="/style.css">'
            '<link rel="icon" href="/icon.svg"><link rel="manifest" href="/manifest.webmanifest">'
            f"{head}<main>{body}</main></html>")


def login_page(error=""):
    note = f'<p class="bad">{escape(error)}</p>' if error else ""
    return page("Log in", '<form class="login panel" method="post" action="/login">'
                '<h1>Coldcase</h1><p class="dim">Enter the dashboard password.</p>' + note +
                '<input type="password" name="password" autocomplete="current-password" '
                'aria-label="Password" required autofocus><button>Log in</button></form>', False)


def load_cases(projects):
    """[(project number, repo, case number, case)], freshly read each time."""
    found = []
    for index, path in enumerate(projects):
        try:
            repo = Repo(path)
            found += [(index, repo, int(n), c) for n, c in Store(repo).cases.items()]
        except (GitError, OSError, ValueError, KeyError):
            continue  # moved, deleted or damaged: show the others
    return found


def haystack(repo, case):
    """Only what an unsolved case already shows."""
    words = [repo.root.name, case["title"], case["brief"], *case["suspects"], *case["targets"]]
    if case["status"] in ("solved", "revealed"):
        words += [case["message"], *case["source"]]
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


def index_page(cases, query):
    text = query.get("q", "").strip()
    status, level = query.get("status", ""), query.get("level", "")
    project = query.get("project", "")
    words = text.casefold().split()
    shown = [(i, repo, n, c) for i, repo, n, c in cases
             if (not status or c["status"] == status)
             and (not level or LEVELS[c["difficulty"]] == level)
             and (not project or str(i) == project)
             and all(w in haystack(repo, c) for w in words)]

    solved = [c for *_, c in cases if c["status"] == "solved"]
    points = sum(c["score"] for c in solved)
    rank = next(name for needed, name in RANKS if points >= needed)
    summary = (f'<p class="summary"><span><b>{len(cases)}</b> cases</span>'
               f'<span><b>{len(solved)}</b> solved</span>'
               f'<span><b>{points}</b> points</span>'
               f'<span>Rank <b>{escape(rank)}</b></span></p>')

    def select(name, current, choices, everything):
        options = f'<option value="">{everything}</option>' + "".join(
            f'<option value="{escape(v)}"{" selected" if v == current else ""}>'
            f"{escape(label)}</option>" for v, label in choices)
        return f'<select name="{name}" aria-label="{name}">{options}</select>'

    names = sorted({(str(i), repo.root.name) for i, repo, *_ in cases}, key=lambda p: p[1])
    form = ('<form class="search" action="/" method="get">'
            f'<input type="search" name="q" value="{escape(text)}" aria-label="Search" '
            'placeholder="Search cases">'
            + select("project", project, names, "All projects")
            + select("status", status, STATUSES.items(), "Any status")
            + select("level", level, [(v, v) for v in LEVELS.values()], "Any difficulty")
            + "<button>Search</button></form>")

    rows = "".join(
        f'<a class="row" href="/case?{urlencode({"p": i, "n": n})}">'
        f'<span class="num">#{n:04d}</span>'
        f'<span><span class="title">{escape(c["title"])}</span>'
        f'<span class="meta">{escape(repo.root.name)}: {escape(c["brief"])}</span></span>'
        f'{pips(c)}{status_text(c)}</a>'
        for i, repo, n, c in shown)
    if not cases:
        body = '<p class="dim">No cases yet. Run <code>coldcase scan</code> in a project.</p>'
    elif not shown:
        body = '<p class="dim">No cases match. <a href="/">Clear the search</a></p>'
    else:
        body = (f'<p class="dim">{len(shown)} of {len(cases)} case(s)</p>'
                f'<div class="list">{rows}</div>')
    return page("Cases", f"{summary}{form}{body}")


def items(values):
    return "<ul>" + "".join(f"<li><code>{escape(v)}</code></li>" for v in values) + "</ul>"


def diff_html(text):
    kinds = {"+": "add", "-": "del", "@": "hunk"}
    lines = (f'<span class="{"" if line[:3] in ("+++", "---") else kinds.get(line[:1], "")}">'
             f"{escape(line)}</span>"
             for line in text.splitlines())
    return "<pre>" + "\n".join(lines) + "</pre>"


def case_page(repo, number, case):
    body = (f'<p><a class="dim" href="/">&larr; All cases</a></p><div class="panel">'
            f'<h1>{escape(case["title"])}</h1>'
            f'<div class="dim"><span class="num">#{number:04d}</span> {escape(repo.root.name)}'
            f', par {PAR_MINUTES[case["difficulty"]]} min</div>'
            f'<p>{pips(case)} {status_text(case)}</p>'
            f'<h3>Reported</h3>{escape(case["brief"])}'
            f'<h3>Failing tests</h3>{items(case["targets"])}'
            f'<h3>Suspects</h3>{items(case["suspects"])}</div>')
    if case["status"] in ("solved", "revealed"):
        try:
            diff = diff_html(repo.diff(case["parent"], case["sha"], case["source"]))
        except GitError:
            diff = '<p class="dim">That commit is no longer in the repository.</p>'
        body += (f'<div class="panel"><h3>Original fix <span class="num">'
                 f'{escape(case["sha"][:12])}</span></h3>'
                 f'<pre>{escape(case["message"])}</pre><h3>Changes</h3>{diff}</div>')
    else:
        how = (f"coldcase open {number}" if case["status"] == "new" else "coldcase solve")
        body += (f'<div class="panel dim">The answer stays hidden until this case is closed. '
                 f"Work on it in your terminal: <code>{how}</code></div>")
    return page(case["title"], body)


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
        if not self.server.guard.valid(self.token()):
            if url.path == "/login":
                return self.send(200, login_page())
            return self.redirect("/login")
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        cases = load_cases(self.server.projects())
        if url.path == "/":
            return self.send(200, index_page(cases, query))
        if url.path == "/case":
            for index, repo, number, case in cases:
                if (str(index), str(number)) == (query.get("p"), query.get("n")):
                    return self.send(200, case_page(repo, number, case))
        return self.send(404, page("Not found", '<p>Not found. <a href="/">All cases</a></p>'))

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
        if not 0 <= length <= 4096:
            return self.send(413, "Too large.", "text/plain")
        form = parse_qs(self.rfile.read(length).decode("utf-8", errors="replace"))
        if self.path == "/logout":
            self.server.guard.logout(self.token())
            return self.redirect("/login", self.cookie("", 0))
        if self.path == "/login":
            token, error = self.server.guard.login(
                form.get("password", [""])[0], self.client_address[0])
            if token:
                return self.redirect("/", self.cookie(token, 12 * 3600))
            return self.send(401, login_page(error))
        return self.send(404, "Not found.", "text/plain")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let another program share our port.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, address, guard, projects, hosts, secure):
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        self.guard, self.projects, self.hosts, self.secure = guard, projects, hosts, secure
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
