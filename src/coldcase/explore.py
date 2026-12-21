"""Dashboard pages about the whole archive: cold spots, lessons, trails and badges.

Pages take (dashboard cases, visible projects, query) and return (title, body).
"""
from html import escape
from urllib.parse import urlencode

from . import progress, trails
from .gitrepo import GitError


def current(yes):
    return ' aria-current="true"' if yes else ""


def head(title, text):
    return (f'<div class="head"><h1>{title}</h1></div>'
            f'<p class="dim about">{text}</p>')


def case_link(index, number, case):
    return (f'<a class="link" href="/case?{escape(urlencode({"p": index, "n": number}))}">'
            f'{escape(case["title"])}</a>')


def spots(cases, repos, query):
    top = head("Cold spots", "The files that bug fixes keep coming back to")
    if not repos:
        return "Cold spots", top + '<p class="empty">No projects yet</p>'
    chosen = next((r for r in repos if str(r[0]) == query.get("project")), repos[0])
    index, repo = chosen
    if len(repos) > 1:
        top += '<div class="tabs" role="navigation" aria-label="Projects">' + "".join(
            f'<a href="/spots?project={i}"{current(i == index)}>{escape(r.root.name)}</a>'
            for i, r in repos) + "</div>"
    try:
        found, hidden = progress.cold_spots(repo, [c for i, _, _, c in cases if i == index])
    except GitError:
        found, hidden = [], 0
    if not found:
        return "Cold spots", top + '<p class="empty">No bug fixes found in this history</p>'
    most = found[0][1]
    rows = "".join(
        f'<div class="row"><code>{escape(path)}</code>'
        f'<progress value="{fixes}" max="{most}" aria-hidden="true"></progress>'
        f'<span>{fixes}</span><span class="dim">{changes}</span>'
        f'<span class="dim">{progress.ago(last)}</span></div>'
        for path, fixes, changes, last in found)
    note = (f'<p class="dim foot">{hidden} unsolved case{"" if hidden == 1 else "s"} left out, '
            "so this gives nothing away</p>") if hidden else ""
    return "Cold spots", (
        top + '<div class="spots"><div class="row labels"><span>File</span><span></span>'
        f"<span>Fixes</span><span>Changes</span><span>Last fix</span></div>{rows}</div>{note}")


def lessons(cases, repos, query):
    search = query.get("q", "").strip()
    words = search.casefold().split()
    found = [(i, repo, n, c) for i, repo, n, c in cases
             if c.get("debrief") and c["status"] in progress.CLOSED
             and all(w in f'{c["debrief"]} {c["title"]} {repo.root.name}'.casefold()
                     for w in words)]
    rows = "".join(
        f'<li><p class="lesson">{escape(c["debrief"])}</p>'
        f'<p class="dim">{case_link(i, n, c)}, {escape(repo.root.name)}</p></li>'
        for i, repo, n, c in found)
    empty = ("No lessons match" if words else
             "No lessons yet. Close a case, then run <code>coldcase debrief</code>.")
    body = f'<ul class="lessons">{rows}</ul>' if rows else f'<p class="empty">{empty}</p>'
    return "Lessons", (
        head("Lessons", "What caused each bug, in the words of whoever solved it")
        + '<form class="find" method="get" action="/lessons">'
          f'<input type="search" name="q" value="{escape(search)}" aria-label="Search lessons" '
          'placeholder="Search lessons"><button class="button">Search</button></form>' + body)


def trail_page(cases, repos, query):
    blocks = ""
    for index, repo in repos:
        mine = {str(n): c for i, _, n, c in cases if i == index}
        for trail in trails.load(repo):
            steps = trails.progress(trail, mine)
            closed = sum(bool(c and c["status"] in progress.CLOSED) for *_, c in steps)
            rows = "".join(
                f'<li><span>{case_link(index, number, case) if case else "Not opened yet"}</span>'
                '<span class="dim">'
                f'{"Done" if case and case["status"] in progress.CLOSED else "To do"}</span></li>'
                for _, number, case in steps)
            about = f'<p class="dim">{escape(trail["about"])}</p>' if trail["about"] else ""
            blocks += (
                f'<section class="block"><h2>{escape(trail["name"])}</h2>{about}'
                f'<p class="dim">{escape(repo.root.name)}, {closed} of {len(steps)} done</p>'
                f'<progress value="{closed}" max="{max(1, len(steps))}" aria-hidden="true">'
                f'</progress><ol class="trail">{rows}</ol><p class="dim">Continue from your '
                f'terminal with <code>coldcase trail start {escape(trail["id"])}</code></p>'
                "</section>")
    return "Trails", (head("Trails", "Cases a teammate picked, in order, to learn a codebase")
                      + (blocks or '<p class="empty">No trails yet. Make one with '
                                   '<code>coldcase trail create "Welcome" 3 1 5</code></p>'))


def badge_page(cases, repos, query):
    rows = "".join(
        f'<li{" class=done" if have >= needed else ""}><span class="mark" aria-hidden="true"></span>'
        f'<div><h2>{escape(name)}</h2><p class="dim">{escape(how)}</p></div><span class="dim">'
        f'{"Earned" if have >= needed else f"{have} of {needed}"}</span></li>'
        for name, how, have, needed in progress.badges([c for *_, c in cases]))
    return "Badges", (head("Badges", "Earned across every project you can see")
                      + f'<ul class="badges">{rows}</ul>')


PAGES = {"/spots": spots, "/lessons": lessons, "/trails": trail_page, "/badges": badge_page}
LINKS = [("/trails", "Trails"), ("/lessons", "Lessons"), ("/spots", "Cold spots"),
         ("/badges", "Badges")]
