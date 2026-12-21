import http.client
import http.server
import json
import os
import threading
import time
from urllib.parse import urlencode

import pytest

from coldcase import auth, dashboard, github, projects, service
from coldcase.cli import main

PASSWORD = "correct horse battery"
SECRET_WORD = "secretculprit"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("COLDCASE_PASSWORD", raising=False)
    return tmp_path


@pytest.fixture
def project(tmp_path):
    import subprocess
    root = tmp_path / "shop"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    base = {"sha": "a" * 40, "parent": "b" * 40, "brief": "Totals are wrong",
            "targets": ["t::test_total"], "suspects": ["shop.py", "till.py"],
            "source": [SECRET_WORD + ".py"], "message": "fix " + SECRET_WORD,
            "difficulty": 1, "hints": 0, "attempts": 0}
    cases = {"1": dict(base, title="The <script>alert(1)</script> Affair", status="new"),
             "2": dict(base, title="The Solved One", status="solved", score=80)}
    (root / ".git/coldcase").mkdir()
    (root / ".git/coldcase/cases.json").write_text(json.dumps({"python": None, "cases": cases}))
    return root


@pytest.fixture
def accounts(home):
    accounts = auth.Accounts(rounds=10)
    accounts.reset_first_admin(PASSWORD)
    return accounts


@pytest.fixture
def server(project, accounts):
    return dashboard.create(auth.Guard(accounts), lambda: [str(project), *projects.load()], port=0)


@pytest.fixture
def site(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(method, path, body=None, cookie=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        sent = dict(headers or {})
        if cookie:
            sent["Cookie"] = cookie
        conn.request(method, path, urlencode(body, doseq=True) if body else None, sent)
        response = conn.getresponse()
        text = response.read().decode()
        conn.close()
        return response.status, dict(response.getheaders()), text

    yield request
    server.shutdown()
    server.server_close()


def login(site, name="admin", password=PASSWORD):
    status, headers, _ = site("POST", "/login", {"username": name, "password": password})
    assert status == 303
    return headers["Set-Cookie"].split(";")[0]


@pytest.mark.parametrize("path", ["/", "/case?p=0&n=1", "/?q=shop", "/anything", "/account",
                                  "/admin", "/admin/user?name=admin", "/admin/github"])
def test_nothing_shows_without_login(site, path):
    status, headers, text = site("GET", path)
    assert (status, headers["Location"], text) == (303, "/login", "")
    assert site("GET", path, cookie="coldcase=guess")[0] == 303


def test_login_cookie_and_headers(site):
    status, headers, _ = site("POST", "/login", {"username": "admin", "password": PASSWORD})
    cookie = headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert headers["Cache-Control"] == "no-store"


def test_wrong_passwords_get_locked_out(site):
    for _ in range(5):
        status, headers, _ = site("POST", "/login", {"username": "admin", "password": "nope"})
        assert status == 401 and "Set-Cookie" not in headers
    status, _, text = site("POST", "/login", {"username": "admin", "password": PASSWORD})
    assert status == 401 and "Too many attempts" in text


def test_logout_ends_the_session(site):
    cookie = login(site)
    assert site("GET", "/", cookie=cookie)[0] == 200
    site("POST", "/logout", cookie=cookie)
    assert site("GET", "/", cookie=cookie)[0] == 303


def test_other_sites_are_refused(site):
    assert site("GET", "/", headers={"Host": "evil.example"})[0] == 421
    assert site("POST", "/login", {"username": "admin", "password": PASSWORD},
                headers={"Origin": "http://evil.example"})[0] == 403
    assert site("POST", "/login", {"password": "x" * 5000})[0] == 413


def test_search_and_filters(site):
    cookie = login(site)
    get = lambda query: site("GET", "/?" + urlencode(query), cookie=cookie)[2]
    assert "2 of 2" in get({"q": "till.py totals"})
    assert "1 of 2" in get({"status": "solved"})
    assert "No cases match" in get({"level": "hard"})
    assert "No cases match" in get({"q": "zebra"})


def test_sidebar_links_keep_the_other_filters(site):
    cookie = login(site)
    text = site("GET", "/?" + urlencode({"q": 'a"><zz', "status": "unsolved"}), cookie=cookie)[2]
    assert "No cases match" in text and '"><zz' not in text
    text = site("GET", "/?status=unsolved&level=easy", cookie=cookie)[2]
    assert "1 of 2" in text and "The Solved One" not in text
    assert 'href="/?status=solved&amp;level=easy"><span>Solved</span><span>1</span>' in text
    assert '<input type="hidden" name="level" value="easy">' in text


def test_text_is_escaped(site):
    cookie = login(site)
    for path in ("/", "/case?p=0&n=1"):
        text = site("GET", path, cookie=cookie)[2]
        assert "<script>" not in text and "&lt;script&gt;" in text


def test_black_bars_give_nothing_away():
    case = {"status": "new", "source": ["a.py"]}
    longer = {"status": "open", "source": ["a/much/longer/name.py", "b.py"]}
    assert dashboard.culprit(case) == dashboard.culprit(longer) == dashboard.BAR


def test_answers_stay_hidden_until_closed(site):
    cookie = login(site)
    assert SECRET_WORD not in site("GET", "/case?p=0&n=1", cookie=cookie)[2]
    assert SECRET_WORD in site("GET", "/case?p=0&n=2", cookie=cookie)[2]
    # searching can't be used to guess the answer either
    text = site("GET", "/?q=" + SECRET_WORD, cookie=cookie)[2]
    assert "1 of 2" in text and "The Solved One" in text


def test_archive_pages(site, project, accounts):
    path = project / ".git/coldcase/cases.json"
    data = json.loads(path.read_text())
    data["cases"]["1"].update(debrief="LEAK", note="mind <b>this")
    data["cases"]["2"].update(debrief="off <by> one")
    path.write_text(json.dumps(data))
    trail = project / ".coldcase/trails/welcome.json"
    trail.parent.mkdir(parents=True)
    trail.write_text(json.dumps({"name": "Hi <i>", "cases": [{"sha": "a" * 40}, {"sha": "c" * 40}]}))
    cookie = login(site)
    lessons = site("GET", "/lessons", cookie=cookie)[2]
    assert "off &lt;by&gt; one" in lessons and "LEAK" not in lessons
    assert "No lessons match" in site("GET", "/lessons?q=zebra", cookie=cookie)[2]
    trails = site("GET", "/trails", cookie=cookie)[2]
    assert "Hi &lt;i&gt;" in trails and "Not opened yet" in trails
    assert "1 of 1" not in trails and "Earned" in site("GET", "/badges", cookie=cookie)[2]
    case = site("GET", "/case?p=0&n=1", cookie=cookie)[2]
    assert "mind &lt;b&gt;this" in case and "LEAK" not in case
    assert site("GET", "/spots", cookie=cookie)[0] == 200  # a repository without commits

    status, headers, text = site("GET", "/card?p=0&n=2", cookie=cookie)
    assert status == 200 and headers["Content-Type"].startswith("image/svg+xml")
    assert "attachment" in headers["Content-Disposition"] and SECRET_WORD not in text
    assert site("GET", "/card?p=0&n=1", cookie=cookie)[0] == 404  # not solved

    accounts.add("sam", PASSWORD)  # sees no projects
    sam = login(site, "sam")
    for page in ("/lessons", "/trails", "/spots", "/badges"):
        status, _, text = site("GET", page, cookie=sam)
        assert status == 200 and "off &lt;by" not in text and "Hi &lt;i" not in text
        assert "shop" not in text and site("GET", page)[0] == 303
    assert site("GET", "/card?p=0&n=2", cookie=sam)[0] == 404


def test_refuses_plain_http_to_the_network(accounts):
    guard = auth.Guard(accounts)
    with pytest.raises(ValueError, match="plain HTTP"):
        dashboard.create(guard, list, host="0.0.0.0", port=0)
    with pytest.raises(ValueError, match="allow-host"):
        dashboard.create(guard, list, host="0.0.0.0", port=0, behind_proxy=True)


def test_password_is_stored_hashed(home):
    auth.Accounts(rounds=10).reset_first_admin(PASSWORD)
    path = home / ".coldcase/dashboard.json"
    assert PASSWORD not in path.read_text()
    assert auth.check(auth.Accounts().get("admin").record, PASSWORD)
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600


def test_the_old_shared_password_becomes_the_admin(home):
    projects.write_private(home / ".coldcase/dashboard.json", auth.make_record(PASSWORD, 10))
    accounts = auth.open_accounts()
    assert accounts.get("admin").admin and auth.check(accounts.get("admin").record, PASSWORD)


def test_admins_create_accounts_that_see_only_their_projects(site, project):
    admin = login(site)
    new = {"username": "Sam", "password": "sams long password", "role": "member"}
    assert site("POST", "/admin/add", new, admin)[1]["Location"] == "/admin?done=added"
    assert "sam" in site("GET", "/admin", cookie=admin)[2]
    sam = login(site, "sam", "sams long password")
    assert "The Solved One" not in site("GET", "/", cookie=sam)[2]
    assert site("GET", "/case?p=0&n=2", cookie=sam)[0] == 404
    change = {"name": "sam", "role": "member", "project": [dashboard.admin.key(project)]}
    assert site("POST", "/admin/access", change, admin)[0] == 303
    assert "The Solved One" in site("GET", "/", cookie=sam)[2]


def test_members_cannot_reach_admin_pages_or_actions(site, accounts):
    accounts.add("sam", PASSWORD, projects=None)
    sam = login(site, "sam")
    for path in ("/admin", "/admin/user?name=admin", "/admin/github"):
        assert site("GET", path, cookie=sam)[0] == 404
    assert "/admin" not in site("GET", "/", cookie=sam)[2]
    for path in set(dashboard.admin.ACTIONS) - {"/account"}:
        form = {"name": "sam", "username": "eve", "password": PASSWORD, "role": "admin"}
        assert site("POST", path, form, sam)[0] == 404
        assert site("POST", path, form)[1]["Location"] == "/login"
    assert [(u.name, u.admin) for u in accounts.all()] == [("admin", True), ("sam", False)]


def test_admin_forms_refuse_other_sites(site, accounts):
    status, *_ = site("POST", "/admin/add", {"username": "eve", "password": PASSWORD},
                      login(site), {"Origin": "http://evil.example"})
    assert status == 403 and not accounts.get("eve")


def test_removal_and_new_passwords_end_sessions_at_once(site, accounts):
    admin = login(site)
    for name in ("sam", "kim"):
        accounts.add(name, PASSWORD)
    sam, kim = login(site, "sam"), login(site, "kim")
    site("POST", "/admin/remove", {"name": "sam"}, admin)
    site("POST", "/admin/password", {"name": "kim", "password": "another password"}, admin)
    assert site("GET", "/", cookie=sam)[0] == site("GET", "/", cookie=kim)[0] == 303
    assert site("GET", "/", cookie=admin)[0] == 200


def test_there_is_always_an_admin(site, accounts):
    cookie = login(site)
    assert site("POST", "/admin/remove", {"name": "admin"}, cookie)[0] == 400
    assert site("POST", "/admin/access", {"name": "admin", "role": "member"}, cookie)[0] == 400
    with pytest.raises(auth.AuthError, match="at least one admin"):
        accounts.remove("admin")


def test_bad_accounts_are_explained_and_escaped(site, accounts):
    cookie = login(site)
    status, _, text = site("POST", "/admin/add",
                           {"username": "<b>x", "password": PASSWORD}, cookie)
    assert status == 400 and "Usernames use" in text and "<b>x" not in text
    assert "10 characters" in site("POST", "/admin/add", {"username": "sam", "password": "x"},
                                   cookie)[2]
    assert "already taken" in site("POST", "/admin/add",
                                   {"username": "admin", "password": PASSWORD}, cookie)[2]


def test_changing_your_own_password(site):
    cookie = login(site)
    new = {"new": "a whole new password", "again": "a whole new password"}
    assert site("POST", "/account", {"old": "nope", **new}, cookie)[0] == 400
    assert site("POST", "/account", {"old": PASSWORD, **new}, cookie)[0] == 303
    assert site("GET", "/", cookie=cookie)[0] == 303
    login(site, password="a whole new password")


def test_set_password_reaches_a_running_dashboard(site, home):
    cookie = login(site)
    auth.Accounts(rounds=10).reset_first_admin("typed in a terminal")
    assert site("GET", "/", cookie=cookie)[0] == 303
    login(site, password="typed in a terminal")


TOKEN = "github_pat_" + "a" * 30


@pytest.fixture
def linked(server, project, tmp_path, monkeypatch):
    """A pretend GitHub with one private repository."""
    import subprocess
    remote = tmp_path / "remote/sam/secret.git"
    remote.mkdir(parents=True)
    git = ["git", "-c", "user.name=x", "-c", "user.email=x@x"]
    subprocess.run(["git", "init", "-q"], cwd=remote, check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], cwd=remote, check=True)
    answers = {"/user": {"login": "sam"}}
    monkeypatch.setattr(github, "WEB", (tmp_path / "remote").as_uri())
    monkeypatch.setattr(github, "api", lambda path, token: answers.get(
        path, [{"full_name": "sam/secret", "private": True}]))
    server.github.connect(TOKEN)
    return server.github


def test_github_repositories_can_be_added(site, linked, home):
    cookie = login(site)
    text = site("GET", "/admin/github", cookie=cookie)[2]
    assert "sam/secret" in text and "Private" in text and TOKEN not in text
    for _ in range(2):  # download, then update
        assert site("POST", "/admin/github/fetch", {"repo": "sam/secret"}, cookie)[0] == 303
        for _ in range(200):
            if not linked.busy():
                break
            time.sleep(0.05)
        assert linked.jobs == {}
    folder = home / ".coldcase/github/sam/secret"
    assert projects.load() == [str(folder.resolve())]
    assert TOKEN not in (folder / ".git/config").read_text()
    assert "coldcase scan" in site("GET", "/admin/github", cookie=cookie)[2]
    site("POST", "/admin/github/unlink", cookie=cookie)
    assert not linked.path.exists() and folder.exists()


@pytest.mark.parametrize("name", ["../x", "a/..", "a/../b", "-x/y", "a/b/c", "a", "", "a/b\n"])
def test_odd_repository_names_are_refused(home, name):
    with pytest.raises(github.GitHubError):
        github.GitHub().folder(name)


def test_the_token_never_follows_a_redirect(monkeypatch):
    seen = []

    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(github, "API", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with pytest.raises(github.GitHubError):
        github.api("/user", TOKEN)
    server.shutdown()
    server.server_close()
    assert seen == ["/user"]


def test_short_passwords_are_refused(home, monkeypatch, capsys):
    monkeypatch.setenv("COLDCASE_PASSWORD", "short")
    assert main(["dashboard", "--port", "0"]) == 2
    assert "at least 10" in capsys.readouterr().err


def test_projects_are_remembered_once(home):
    projects.remember("/a")
    projects.remember("/a")
    assert projects.load() == ["/a"]


def test_app_files_are_public_and_harmless(site):
    for path in ("/manifest.webmanifest", "/icon.svg", "/style.css"):
        status, _, text = site("GET", path)
        assert status == 200 and "shop" not in text


def test_finds_scanned_projects_in_a_folder(project, tmp_path):
    from coldcase.cli import projects_in
    (tmp_path / "not-scanned").mkdir()
    assert projects_in([tmp_path]) == [str(project)]


def test_systemd_unit_quotes_paths():
    text = service.unit_text(["/a b/python", "-m", "coldcase"], "/usr/bin", False)
    assert 'ExecStart="/a b/python" "-m" "coldcase"' in text
    assert "WantedBy=default.target" in text


def test_install_refuses_network_settings(home, monkeypatch, capsys):
    monkeypatch.setattr(service, "install", lambda port: pytest.fail("must not install"))
    assert main(["dashboard", "--install", "--host", "0.0.0.0"]) == 2
    assert "this computer only" in capsys.readouterr().err


def test_install_saves_the_password_first(home, monkeypatch):
    ports = []
    monkeypatch.setattr(service, "install", ports.append)
    monkeypatch.setenv("COLDCASE_PASSWORD", PASSWORD)
    assert main(["dashboard", "--install", "--port", "9999"]) == 0
    assert ports == [9999] and auth.check(auth.Accounts().get("admin").record, PASSWORD)
