"""Ranks, badges, cold spots and share cards: what the cases add up to."""
import textwrap
import time
from html import escape

from .cases import FIX_WORDS, PAR_MINUTES, is_source

LEVELS = {1: "easy", 2: "medium", 3: "hard"}
CLOSED = ("solved", "revealed")
RANKS = [(2000, "Legend"), (800, "Chief Inspector"), (300, "Inspector"),
         (100, "Detective"), (0, "Rookie")]

# (name, how to earn it, how many are needed, which cases count)
BADGES = [
    ("First case", "Solve a case", 1, lambda c: True),
    ("First theory", "Solve a case on the first attempt", 1, lambda c: c["attempts"] == 1),
    ("No help needed", "Solve a hard case without hints", 1,
     lambda c: c["difficulty"] == 3 and not c["hints"]),
    ("Beat the clock", "Solve 3 cases within par", 3,
     lambda c: c.get("minutes", 1e9) <= PAR_MINUTES[c["difficulty"]]),
    ("Sharp eye", "Accuse the right suspect 3 times", 3, lambda c: c.get("accusation") == "right"),
    ("Archivist", "Write 5 debriefs", 5, lambda c: c.get("debrief")),
    ("Ten down", "Solve 10 cases", 10, lambda c: True),
]


def rank(points):
    return next(name for needed, name in RANKS if points >= needed)


def badges(cases):
    """[(name, how, progress, needed)] for these cases."""
    solved = [c for c in cases if c["status"] == "solved"]
    return [(name, how, min(needed, sum(bool(counts(c)) for c in solved)), needed)
            for name, how, needed, counts in BADGES]


def earned(cases):
    return [name for name, _, have, needed in badges(cases) if have >= needed]


def cold_spots(repo, cases, limit=15):
    """([(path, fixes, changes, last fix)], cases left out): where bugs keep coming back.

    Fixes behind unsolved cases are left out, so this gives nothing away.
    """
    secret = {c["sha"] for c in cases if c["status"] not in CLOSED}
    alive = set(repo.files("HEAD"))
    fixes, changes, last = {}, {}, {}
    for sha, when, message, paths in repo.history():
        if sha in secret:
            continue
        for path in paths:
            if path in alive and is_source(path):
                changes[path] = changes.get(path, 0) + 1
                if FIX_WORDS.search(message):
                    fixes[path] = fixes.get(path, 0) + 1
                    last[path] = max(when, last.get(path, 0))
    ranked = sorted(fixes, key=lambda p: (-fixes[p], -last[p], p))
    return [(p, fixes[p], changes[p], last[p]) for p in ranked[:limit]], len(secret)


def ago(when, now=None):
    days = int(((now or time.time()) - when) / 86400)
    for size, unit in ((365, "year"), (30, "month"), (1, "day")):
        if days >= size:
            count = days // size
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    return "today"


def share_card(case):
    """An SVG of a solved case. No code, file names or project name."""
    title = textwrap.wrap(case["title"], 30)[:3]
    dots = "●" * case["difficulty"] + "○" * (3 - case["difficulty"])
    minutes = case.get("minutes", 0)
    facts = [f"{dots}  {LEVELS[case['difficulty']].capitalize()}",
             "Under a minute" if minutes < 1 else f"{minutes:.0f} min",
             f"{case['hints']} hint{'' if case['hints'] == 1 else 's'}",
             *(["Named the culprit"] if case.get("accusation") == "right" else [])]
    sans = 'font-family="system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif"'
    mono = 'font-family="Courier New,Courier,monospace"'
    lines = "".join(f'<text x="136" y="{240 + i * 62}" font-size="52" font-weight="500" {sans} '
                    f'fill="#231e16">{escape(line)}</text>' for i, line in enumerate(title))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" '
            'height="630" role="img" aria-label="A solved Coldcase case">'
            '<rect width="1200" height="630" fill="#141415"/>'
            '<path d="M64 104a20 20 0 0 1 20-20h236a20 20 0 0 1 20 20v36H1112a24 24 0 0 1 24 24v378'
            'a24 24 0 0 1-24 24H88a24 24 0 0 1-24-24z" fill="#cfae74"/>'
            f'<text x="92" y="122" font-size="24" {mono} fill="#231e16">Case closed</text>'
            '<rect x="88" y="164" width="1024" height="378" rx="6" fill="#f2eada"/>'
            f'{lines}<text x="136" y="{440 + 4 * (len(title) == 3)}" font-size="26" {sans} '
            f'fill="#655a48" xml:space="preserve">{escape("     ".join(facts))}</text>'
            f'<text x="136" y="506" font-size="36" font-weight="500" {sans} fill="#231e16">'
            f'{case["score"]} points</text>'
            f'<text x="1064" y="506" font-size="24" text-anchor="end" {mono} fill="#655a48">'
            'coldcase</text></svg>\n')
