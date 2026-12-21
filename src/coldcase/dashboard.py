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
STATUSES = {"new": "New", "open": "On the case", "solved": "Solved", "revealed": "Gave up"}
CLOSED = ("solved", "revealed")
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
:root{color-scheme:dark;--side:#0f0f10;--bg:#141415;--raised:#232325;--line:rgba(237,237,237,.08);
--text:#ededed;--dim:#a1a1a6;--muted:#85858b;--accent:#d9a441;--ok:#4cc38a;--bad:#e5716f;
--folder:#cfae74;--edge:#bd9b60;--paper:#f2eada;--ink:#231e16;--soft:#655a48;
--type:"Courier Prime","Courier New",Courier,monospace;--ease:150ms cubic-bezier(.22,1,.36,1)}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;background:var(--bg);color:var(--text);
font:14px/20px ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
a{color:inherit;text-decoration:none}
p{margin:0}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
input,button{font:inherit;color:inherit}
button{cursor:pointer}
code,pre,.type{font-family:var(--type)}
.dim{color:var(--dim)}
.app{display:grid;grid-template-columns:256px minmax(0,1fr);min-height:100vh}
.side{position:sticky;top:0;height:100vh;overflow-y:auto;display:flex;flex-direction:column;
padding:16px;background:var(--side);border-right:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:8px;height:32px;padding:0 8px;font-size:16px;font-weight:500}
.search{display:flex;margin-top:16px;background:var(--raised);border:1px solid var(--line);border-radius:8px}
.search input{flex:1;min-width:0;height:34px;padding:0 0 0 12px;background:none;border:0;border-radius:8px}
.search button{width:36px;padding:0;background:none;border:0;border-radius:8px;color:var(--muted);
display:grid;place-items:center;transition:color var(--ease)}
.search button:hover{color:var(--text)}
nav h2{margin:24px 0 8px;padding:0 8px;font-size:12px;line-height:16px;font-weight:400;color:var(--muted)}
nav a,.out button{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;height:32px;
padding:0 8px;border-radius:8px;color:var(--dim);transition:color var(--ease),background-color var(--ease)}
nav a+a{margin-top:2px}
nav a span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
nav a span:last-child{color:var(--muted);font-size:12px}
nav a:hover,.out button:hover{color:var(--text)}
nav a[aria-current]{background:var(--raised);color:var(--text)}
nav a[aria-current] span:last-child{color:var(--accent)}
.out{margin-top:auto;padding-top:24px}
.out button{background:none;border:0}
main{width:100%;max-width:1440px;padding:32px}
.head{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:8px 24px;margin-bottom:24px}
h1{margin:0;font-size:28px;line-height:32px;font-weight:500}
.row{display:grid;grid-template-columns:40px minmax(0,5fr) minmax(0,6fr) 144px 56px 112px;gap:24px;
align-items:center;height:48px;padding:0 12px;border-top:1px solid var(--line);transition:background-color var(--ease)}
.many .row{grid-template-columns:40px minmax(0,5fr) minmax(0,5fr) 104px 144px 56px 112px}
a.row:hover{background:var(--raised)}
.row>*{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.labels{height:32px;border:0;font-size:12px}
.labels span{color:var(--muted)}
.num{color:var(--muted)}
.title{font-weight:500}
.brief,.where,.status{color:var(--dim)}
.pips{letter-spacing:2px;color:var(--dim)}
.pips .off{color:var(--muted)}
.status.solved{color:var(--ok)}
.status.revealed{color:var(--muted)}
.bar{display:inline-block;vertical-align:middle;width:120px;height:16px;background:#000;
border:1px solid var(--line)}
.empty{padding:24px 12px;border-top:1px solid var(--line);color:var(--dim)}
.empty a,.back:hover{text-decoration:underline;text-underline-offset:4px}
.back{display:inline-block;margin-bottom:24px;color:var(--dim)}
.file{max-width:960px}
.tab{display:inline-block;max-width:80%;padding:8px 20px 4px;background:var(--folder);color:var(--ink);
border-radius:12px 12px 0 0;font-family:var(--type);overflow-wrap:anywhere}
.folder{padding:16px;background:linear-gradient(var(--folder),var(--edge));border-radius:0 16px 16px 16px}
.sheet{padding:32px 40px 40px;background:var(--paper);color:var(--ink);border-radius:4px;
box-shadow:0 1px 2px rgba(0,0,0,.24)}
.facts{display:flex;flex-wrap:wrap;gap:4px 24px;margin-top:12px;color:var(--soft)}
.sheet .pips,.sheet .pips .off,.sheet .status{color:inherit}
.sheet dl{display:grid;grid-template-columns:120px minmax(0,1fr);gap:20px 24px;margin:32px 0 0;
padding-top:24px;border-top:1px solid rgba(35,30,22,.2)}
.sheet dt{color:var(--soft)}
.sheet dd{margin:0;font-family:var(--type);font-size:15px;overflow-wrap:anywhere}
.sheet dd div+div{margin-top:4px}
.sheet .bar{width:240px;border:0}
.next{margin-top:24px;color:var(--dim)}
.next code{color:var(--text)}
.fix{max-width:960px;margin-top:40px}
.fix h2{margin:0 0 12px;font-size:16px;line-height:24px;font-weight:500}
.fix h2 .num{margin-left:8px;font-size:13px;font-weight:400}
pre{margin:0;font-size:13px;line-height:20px;white-space:pre-wrap;overflow-wrap:anywhere}
.fix .diff{margin-top:16px;padding:16px 20px;background:var(--side);border:1px solid var(--line);border-radius:12px}
.add{color:var(--ok)}.del{color:var(--bad)}.hunk{color:var(--muted)}
.login{width:min(400px,100% - 32px);margin:0 auto;padding-top:20vh}
.login .folder{padding:32px;color:var(--ink)}
.login p{margin-top:8px}
.login .bad{font-weight:500;color:#7a1712}
.login input,.login button{display:block;width:100%;height:44px;border-radius:8px}
.login input{margin-top:24px;padding:0 12px;background:var(--paper);color:var(--ink);border:1px solid rgba(35,30,22,.3)}
.login button{margin-top:12px;background:var(--ink);color:var(--paper);border:0;font-weight:500}
.login :focus-visible{outline-color:var(--ink)}
@media(max-width:1640px){.brief{display:none}
.row{grid-template-columns:40px minmax(0,1fr) 144px 56px 112px;gap:16px}
.many .row{grid-template-columns:40px minmax(0,1fr) 104px 144px 56px 112px}}
@media(max-width:960px){.app{display:block}
.side{position:relative;height:auto;padding:12px 16px;border-right:0;border-bottom:1px solid var(--line)}
.search{margin:12px 0 4px}
.search input{height:42px;font-size:16px}
nav h2,.reading nav{display:none}
nav div{display:flex;gap:4px;overflow-x:auto}
nav a,nav a+a{width:auto;height:40px;margin:4px 0 0;flex:none}
.out{position:absolute;top:12px;right:16px;margin:0;padding:0}
main{padding:24px 16px}
.labels,.row .culprit,.row .where{display:none}
.row,.many .row{grid-template-columns:40px minmax(0,1fr) auto;grid-template-rows:20px 20px;gap:4px 8px;
height:auto;padding:12px 0}
.row .title{grid-column:2/4}
.row .pips{grid-column:2;grid-row:2}
.row .status{grid-column:3;grid-row:2}
.folder{padding:8px}
.sheet{padding:24px 16px}
.sheet dl{grid-template-columns:minmax(0,1fr);gap:4px}
.sheet dd{margin-bottom:16px}
.sheet .bar{width:200px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
"""

# Lets browsers install the dashboard as an app with its own window and icon.
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="512" height="512">'
        '<rect width="64" height="64" rx="14" fill="#232325"/>'
        '<path d="M12 20a4 4 0 0 1 4-4h12l5 6h15a4 4 0 0 1 4 4v20a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4z" '
        'fill="#cfae74"/><path d="M20 33h24v7H20z" fill="#000"/></svg>')
MANIFEST = json.dumps({
    "name": "Coldcase", "short_name": "Coldcase", "start_url": "/", "display": "standalone",
    "background_color": "#141415", "theme_color": "#141415",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]})
PUBLIC = {"/style.css": (CSS, "text/css"), "/icon.svg": (ICON, "image/svg+xml"),
          "/manifest.webmanifest": (MANIFEST, "application/manifest+json")}


def page(title, body, side=""):
    if side:
        body = f'<div class="app">{side}<main>{body}</main></div>'
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)} - Coldcase</title><link rel="stylesheet" href="/style.css">'
            '<link rel="icon" href="/icon.svg"><link rel="manifest" href="/manifest.webmanifest">'
            f"{body}</html>")


def login_page(error=""):
    note = f'<p class="bad" role="alert">{escape(error)}</p>' if error else ""
    return page("Log in", '<main class="login"><div class="tab">Confidential</div>'
                '<form class="folder" method="post" action="/login">'
                '<h1>Coldcase</h1><p>Enter the dashboard password</p>' + note +
                '<input type="password" name="password" autocomplete="current-password" '
                'aria-label="Password" required autofocus><button>Log in</button></form></main>')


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
    if case["status"] in CLOSED:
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


def sidebar(cases, query, here=True):
    """Search and filters. Each count is what you get by clicking that link."""
    def group(heading, name, choices):
        pool = select(cases, query, ignore=name)
        links = ""
        for value, label in choices:
            wanted = {k: query[k] for k in FILTERS if query.get(k)}
            wanted[name] = value
            wanted = {k: v for k, v in wanted.items() if v}
            current = ' aria-current="true"' if here and query.get(name, "") == value else ""
            links += (f'<a href="/{escape("?" + urlencode(wanted)) if wanted else ""}"{current}>'
                      f"<span>{escape(label)}</span>"
                      f"<span>{len(select(pool, {name: value}))}</span></a>")
        title = f"<h2>{heading}</h2>" if heading else ""
        return f"{title}<div>{links}</div>"

    names = sorted({(str(i), repo.root.name) for i, repo, *_ in cases}, key=lambda p: p[1])
    kept = "".join(f'<input type="hidden" name="{k}" value="{escape(query[k])}">'
                   for k in FILTERS[1:] if query.get(k))
    return (f'<div class="side{"" if here else " reading"}"><a class="brand" href="/">'
            '<img src="/icon.svg" width="24" height="24" alt="">Coldcase</a>'
            '<form class="search" action="/" method="get" role="search">'
            f'<input type="search" name="q" value="{escape(query.get("q", "").strip())}" '
            f'aria-label="Search cases" placeholder="Search">{kept}'
            f'<button aria-label="Search">{SEARCH_ICON}</button></form><nav aria-label="Cases">'
            + group("Status", "status", [(v, view[0]) for v, view in VIEWS.items()])
            + group("Projects", "project", [("", "All projects"), *names])
            + group("Difficulty", "level", [("", "Any difficulty"),
                                            *((v, v.capitalize()) for v in LEVELS.values())])
            + '</nav><form class="out" method="post" action="/logout">'
              "<button>Log out</button></form></div>")


def index_page(cases, query):
    shown = select(cases, query)
    solved = [c for *_, c in cases if c["status"] == "solved"]
    points = sum(c["score"] for c in solved)
    rank = next(name for needed, name in RANKS if points >= needed)
    many = len({i for i, *_ in cases}) > 1

    rows = "".join(
        f'<a class="row" href="/case?{urlencode({"p": i, "n": n})}">'
        f'<span class="num">{n:03d}</span><span class="title">{escape(c["title"])}</span>'
        f'<span class="brief">{escape(c["brief"])}</span>'
        + (f'<span class="where">{escape(repo.root.name)}</span>' if many else "")
        + f'<span class="culprit">{culprit(c)}</span>{pips(c)}{status_text(c)}</a>'
        for i, repo, n, c in shown)
    if not cases:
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
            f'{points} point{"" if points == 1 else "s"}, rank {escape(rank)}</p></div>')
    return page(title, head + body, sidebar(cases, query))


def items(values):
    return "".join(f"<div>{escape(v)}</div>" for v in values)


def diff_html(text):
    kinds = {"+": "add", "-": "del", "@": "hunk"}
    lines = (f'<span class="{"" if line[:3] in ("+++", "---") else kinds.get(line[:1], "")}">'
             f"{escape(line)}</span>"
             for line in text.splitlines())
    return '<pre class="diff">' + "\n".join(lines) + "</pre>"


def case_page(repo, number, case, cases):
    closed = case["status"] in CLOSED
    body = ('<a class="back" href="/">All cases</a><article class="file">'
            f'<div class="tab">Case {number:03d}, {escape(repo.root.name)}</div>'
            f'<div class="folder"><div class="sheet"><h1>{escape(case["title"])}</h1>'
            f'<div class="facts">{status_text(case)}<span>{pips(case)} '
            f'{LEVELS[case["difficulty"]].capitalize()}</span>'
            f'<span>Par {PAR_MINUTES[case["difficulty"]]} min</span></div>'
            f'<dl><dt>Report</dt><dd>{escape(case["brief"])}</dd>'
            f'<dt>Failing tests</dt><dd>{items(case["targets"])}</dd>'
            f'<dt>Suspects</dt><dd>{items(case["suspects"])}</dd>'
            f'<dt>Culprit</dt><dd>{items(case["source"]) if closed else BAR}</dd>'
            "</dl></div></div></article>")
    if closed:
        try:
            diff = diff_html(repo.diff(case["parent"], case["sha"], case["source"]))
        except GitError:
            diff = '<p class="dim">That commit is no longer in the repository.</p>'
        body += (f'<section class="fix"><h2>Original fix <span class="num type">'
                 f'{escape(case["sha"][:12])}</span></h2>'
                 f'<pre>{escape(case["message"])}</pre>{diff}</section>')
    else:
        how = f"coldcase open {number}" if case["status"] == "new" else "coldcase solve"
        does = "Start this case" if case["status"] == "new" else "Hand in your fix"
        body += f'<p class="next">{does} from your terminal with <code>{how}</code></p>'
    return page(case["title"], body, sidebar(cases, {}, here=False))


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
                    return self.send(200, case_page(repo, number, case, cases))
        return self.send(404, page(
            "Not found", '<h1>Not found</h1><p class="empty"><a href="/">Show all cases</a></p>',
            sidebar(cases, {}, here=False)))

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
