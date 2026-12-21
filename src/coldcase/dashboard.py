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
:root{color-scheme:dark;--bg:#0d1117;--card:#161b22;--line:#30363d;--text:#e6edf3;
--dim:#8b949e;--cyan:#56d4dd;--green:#7ee787;--yellow:#e3b341;--red:#ff7b72}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}
a{color:var(--cyan);text-decoration:none}a:hover{text-decoration:underline}
header{display:flex;gap:16px;align-items:center;justify-content:space-between;
padding:14px 24px;border-bottom:1px solid var(--line)}
header b{letter-spacing:.2em;color:var(--cyan)}
main{max-width:920px;margin:0 auto;padding:24px}
.stats{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:20px}
.stat,.case,.panel{background:var(--card);border:1px solid var(--line);border-radius:10px}
.stat{padding:12px 18px;min-width:130px}
.stat strong{display:block;font-size:22px}
.dim,.stat span{color:var(--dim)}
form.search{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px}
input,select,button{background:var(--card);color:var(--text);border:1px solid var(--line);
border-radius:8px;padding:8px 12px;font:inherit}
input[type=search]{flex:1;min-width:220px}
button{cursor:pointer}button:hover{border-color:var(--cyan)}
.case{display:block;padding:14px 18px;margin-bottom:10px;color:var(--text)}
.case:hover{border-color:var(--cyan);text-decoration:none}
.case h2{margin:0;font-size:16px}
.tag{display:inline-block;border:1px solid var(--line);border-radius:99px;padding:0 10px;
font-size:12px;margin-right:6px}
.easy,.solved{color:var(--green)}.medium,.open{color:var(--yellow)}
.hard,.bad{color:var(--red)}.new{color:var(--cyan)}.revealed{color:var(--dim)}
.panel{padding:20px;margin-bottom:16px}
h1{font-size:22px;margin:0 0 6px}h3{margin:18px 0 6px;font-size:13px;color:var(--dim);
text-transform:uppercase;letter-spacing:.08em}
ul{margin:0;padding-left:20px}code,pre{font:13px/1.5 ui-monospace,monospace}
pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0}
.add{color:var(--green)}.del{color:var(--red)}.hunk{color:var(--cyan)}
.login{max-width:340px;margin:14vh auto}.login input,.login button{width:100%;margin-top:10px}
"""

# Lets browsers install the dashboard as an app with its own window and icon.
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="512" height="512">'
        '<rect width="64" height="64" rx="14" fill="#0d1117"/><circle cx="27" cy="27" r="14" '
        'fill="none" stroke="#56d4dd" stroke-width="5"/><path d="M37.5 37.5 50 50" '
        'stroke="#79c0ff" stroke-width="7" stroke-linecap="round"/></svg>')
MANIFEST = json.dumps({
    "name": "Coldcase", "short_name": "Coldcase", "start_url": "/", "display": "standalone",
    "background_color": "#0d1117", "theme_color": "#0d1117",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]})
PUBLIC = {"/style.css": (CSS, "text/css"), "/icon.svg": (ICON, "image/svg+xml"),
          "/manifest.webmanifest": (MANIFEST, "application/manifest+json")}


def page(title, body, logged_in=True):
    out = ('<form method="post" action="/logout"><button>Log out</button></form>'
           if logged_in else "")
    head = f'<header><a href="/"><b>COLDCASE</b></a>{out}</header>' if logged_in else ""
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


def tags(case):
    level, status = LEVELS[case["difficulty"]], case["status"]
    label = STATUSES[status]
    if status == "solved":
        label += f", {case['score']} points"
    return (f'<span class="tag {level}">{level}</span>'
            f'<span class="tag {escape(status)}">{escape(label)}</span>')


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
    stats = "".join(f'<div class="stat"><span>{label}</span><strong>{escape(str(value))}</strong>'
                    "</div>" for label, value in
                    (("Cases", len(cases)), ("Solved", len(solved)),
                     ("Score", points), ("Rank", rank)))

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
        f'<a class="case" href="/case?{urlencode({"p": i, "n": n})}">'
        f'<h2>{escape(c["title"])}</h2><div class="dim">{escape(repo.root.name)} '
        f'#{n:04d}: {escape(c["brief"])}</div>{tags(c)}</a>'
        for i, repo, n, c in shown)
    if not cases:
        rows = '<p class="dim">No cases yet. Run <code>coldcase scan</code> in a project.</p>'
    elif not shown:
        rows = '<p class="dim">No cases match. <a href="/">Clear the search</a></p>'
    else:
        rows = f'<p class="dim">{len(shown)} of {len(cases)} case(s)</p>' + rows
    return page("Cases", f'<div class="stats">{stats}</div>{form}{rows}')


def items(values):
    return "<ul>" + "".join(f"<li><code>{escape(v)}</code></li>" for v in values) + "</ul>"


def diff_html(text):
    kinds = {"+": "add", "-": "del", "@": "hunk"}
    lines = (f'<span class="{"" if line[:3] in ("+++", "---") else kinds.get(line[:1], "")}">'
             f"{escape(line)}</span>"
             for line in text.splitlines())
    return "<pre>" + "\n".join(lines) + "</pre>"


def case_page(repo, number, case):
    body = (f'<p><a href="/">&larr; All cases</a></p><div class="panel">'
            f'<h1>{escape(case["title"])}</h1>'
            f'<div class="dim">{escape(repo.root.name)} #{number:04d}, '
            f'par {PAR_MINUTES[case["difficulty"]]} min</div>{tags(case)}'
            f'<h3>Reported</h3>{escape(case["brief"])}'
            f'<h3>Failing tests</h3>{items(case["targets"])}'
            f'<h3>Suspects</h3>{items(case["suspects"])}</div>')
    if case["status"] in ("solved", "revealed"):
        try:
            diff = diff_html(repo.diff(case["parent"], case["sha"], case["source"]))
        except GitError:
            diff = '<p class="dim">That commit is no longer in the repository.</p>'
        body += (f'<div class="panel"><h3>Original fix {escape(case["sha"][:12])}</h3>'
                 f'<pre>{escape(case["message"])}</pre><h3>Changes</h3>{diff}</div>')
    else:
        how = (f"coldcase open {number}" if case["status"] == "new" else "coldcase solve")
        body += (f'<div class="panel">The answer stays hidden until this case is closed. '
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
