import http.client
import json
import threading
from urllib.parse import urlencode

import pytest

from coldcase import auth, dashboard, projects, service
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
def site(project):
    guard = auth.Guard(auth.make_record(PASSWORD, rounds=10))
    server = dashboard.create(guard, lambda: [str(project)], port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def request(method, path, body=None, cookie=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        sent = dict(headers or {})
        if cookie:
            sent["Cookie"] = cookie
        conn.request(method, path, urlencode(body) if body else None, sent)
        response = conn.getresponse()
        text = response.read().decode()
        conn.close()
        return response.status, dict(response.getheaders()), text

    yield request
    server.shutdown()
    server.server_close()


def login(site):
    status, headers, _ = site("POST", "/login", {"password": PASSWORD})
    assert status == 303
    return headers["Set-Cookie"].split(";")[0]


@pytest.mark.parametrize("path", ["/", "/case?p=0&n=1", "/?q=shop", "/anything"])
def test_nothing_shows_without_login(site, path):
    status, headers, text = site("GET", path)
    assert (status, headers["Location"], text) == (303, "/login", "")
    assert site("GET", path, cookie="coldcase=guess")[0] == 303


def test_login_cookie_and_headers(site):
    status, headers, _ = site("POST", "/login", {"password": PASSWORD})
    cookie = headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert headers["Cache-Control"] == "no-store"


def test_wrong_passwords_get_locked_out(site):
    for _ in range(5):
        status, headers, _ = site("POST", "/login", {"password": "nope"})
        assert status == 401 and "Set-Cookie" not in headers
    status, _, text = site("POST", "/login", {"password": PASSWORD})
    assert status == 401 and "Too many attempts" in text


def test_logout_ends_the_session(site):
    cookie = login(site)
    assert site("GET", "/", cookie=cookie)[0] == 200
    site("POST", "/logout", cookie=cookie)
    assert site("GET", "/", cookie=cookie)[0] == 303


def test_other_sites_are_refused(site):
    assert site("GET", "/", headers={"Host": "evil.example"})[0] == 421
    assert site("POST", "/login", {"password": PASSWORD},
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


def test_refuses_plain_http_to_the_network():
    guard = auth.Guard(auth.make_record(PASSWORD, rounds=10))
    with pytest.raises(ValueError, match="plain HTTP"):
        dashboard.create(guard, list, host="0.0.0.0", port=0)
    with pytest.raises(ValueError, match="allow-host"):
        dashboard.create(guard, list, host="0.0.0.0", port=0, behind_proxy=True)


def test_password_is_stored_hashed(home):
    auth.save(auth.make_record(PASSWORD, rounds=10))
    stored = (home / ".coldcase/dashboard.json").read_text()
    assert PASSWORD not in stored
    assert auth.check(auth.load_record(), PASSWORD)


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
    assert ports == [9999] and auth.check(auth.load_record(), PASSWORD)
