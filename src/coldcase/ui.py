"""Terminal output: colours, boxes, bars and the scan spinner.

Symbols come from the set that the standard Windows console fonts include, with
plain ASCII as a fallback. Colour is only used in a terminal, and never when
NO_COLOR is set.
"""
import os
import re
import shutil
import sys
import textwrap
import threading
import unicodedata

CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33",
         "blue": "34", "magenta": "35", "cyan": "36"}
ANSI = re.compile(r"\033\[[0-9;]*[mK]")
UNICODE = {"on": "●", "off": "○", "ok": "√", "bad": "×", "go": "►", "dot": "•", "full": "█",
           "empty": "░", "more": "…", "h": "─", "v": "│", "tl": "┌", "tr": "┐", "bl": "└", "br": "┘"}
ASCII = {"on": "*", "off": "-", "ok": "+", "bad": "x", "go": ">", "dot": "-", "full": "#",
         "empty": ".", "more": "~", "h": "-", "v": "|", "tl": "+", "tr": "+", "bl": "+", "br": "+"}
LOGO = """\
 ██████╗ ██████╗ ██╗     ██████╗  ██████╗ █████╗ ███████╗███████╗
██╔════╝██╔═══██╗██║     ██╔══██╗██╔════╝██╔══██╗██╔════╝██╔════╝
██║     ██║   ██║██║     ██║  ██║██║     ███████║███████╗█████╗
██║     ██║   ██║██║     ██║  ██║██║     ██╔══██║╚════██║██╔══╝
╚██████╗╚██████╔╝███████╗██████╔╝╚██████╗██║  ██║███████║███████╗
 ╚═════╝ ╚═════╝ ╚══════╝╚═════╝  ╚═════╝╚═╝  ╚═╝╚══════╝╚══════╝"""

sym = dict(UNICODE)
_color = {"out": False, "err": False}


def setup():
    """Work out what the terminal can do. Called once per command."""
    encoding = getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        "".join(UNICODE.values()).encode(encoding)
        sym.update(UNICODE)
    except (UnicodeEncodeError, LookupError):
        sym.update(ASCII)
    for name, stream, handle in (("out", sys.stdout, -11), ("err", sys.stderr, -12)):
        _color[name] = (stream.isatty() and not os.environ.get("NO_COLOR")
                        and os.environ.get("TERM") != "dumb" and _ansi_works(handle))


def _ansi_works(handle):
    if os.name != "nt":
        return True
    import ctypes  # older Windows consoles need ANSI codes switched on
    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    console, mode = ctypes.c_void_p(kernel.GetStdHandle(handle)), ctypes.c_ulong()
    return bool(kernel.GetConsoleMode(console, ctypes.byref(mode))
                and kernel.SetConsoleMode(console, mode.value | 4))


def paint(text, *styles, stream="out"):
    if not _color[stream] or not styles:
        return text
    return f"\033[{';'.join(CODES[s] for s in styles)}m{text}\033[0m"


def clean(text):
    """Drop control characters, so a commit message can't drive the terminal."""
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc")


def width():
    return max(40, min(shutil.get_terminal_size((80, 24)).columns - 1, 88))


def measure(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else not unicodedata.combining(c)
               for c in ANSI.sub("", text))


def shorten(text, size):
    if measure(text) <= size:
        return text
    while text and measure(text) > size - 1:
        text = text[:-1]
    return text + sym["more"]


def box(title, rows, color="cyan"):
    """A framed panel. Rows may be coloured, but must already fit."""
    size = width()
    title = shorten(title, size - 6)
    edge = lambda text: paint(text, color)
    print(edge(sym["tl"] + sym["h"]) + " " + paint(title, "bold", color) + " "
          + edge(sym["h"] * (size - measure(title) - 5) + sym["tr"]))
    for row in ["", *rows, ""]:
        print(edge(sym["v"]) + " " + row + " " * (size - 4 - measure(row)) + " " + edge(sym["v"]))
    print(edge(sym["bl"] + sym["h"] * (size - 2) + sym["br"]))


def wrap(text, size=None):
    return textwrap.wrap(clean(text), size or width() - 4) or [""]


def field(label, lines, *styles):
    """Rows for a box: a label with one or more values lined up beside it."""
    room = width() - 4 - 12
    return [paint(f"{label if i == 0 else '':<12}", "dim") + paint(shorten(line, room), *styles)
            for i, line in enumerate(lines)]


def bar(value, total, size=20, color="green"):
    filled = max(round(size * value / total), value > 0) if total else 0
    return paint(sym["full"] * filled, color) + paint(sym["empty"] * (size - filled), "dim")


def pips(on, total, color):
    return paint(sym["on"] * on, color) + paint(sym["off"] * (total - on), "dim")


def command(text):
    return paint(text, "bold", "cyan")


def ok(text):
    print(f"{paint(sym['ok'], 'bold', 'green')} {text}")


def tip(text):
    print(f"{paint(sym['go'], 'cyan')} {text}")


def error(text):
    mark = sym["bad"] if (getattr(sys.stderr, "encoding", "") or "").lower() == "utf-8" else "x"
    print(paint(f"{mark} coldcase:", "bold", "red", stream="err") + f" {clean(text)}",
          file=sys.stderr)


def logo():
    lines = LOGO.splitlines()
    if sym["full"] == "█" and width() > max(map(len, lines)):
        for i, line in enumerate(lines):
            print(paint(line, "bold", "cyan" if i < 3 else "blue"))
    else:
        print(paint("COLDCASE", "bold", "cyan"))


class Spinner:
    """A live status line. Silent when the output isn't a terminal."""

    def __init__(self):
        self.text = ""
        self.live = _color["out"]
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        if self.live:
            self.thread.start()
        return self

    def __exit__(self, *_):
        if self.live:
            self.stop.set()
            self.thread.join()
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()

    def _run(self):
        step = 0
        while not self.stop.wait(0.1):
            with self.lock:
                line = shorten(self.text, width() - 4)
                frame = paint("|/-\\"[step % 4], "bold", "cyan")
                sys.stdout.write(f"\r{frame} {line}\033[K")
                sys.stdout.flush()
            step += 1

    def print(self, text):
        """Print a permanent line above the spinner."""
        with self.lock:
            print(("\r\033[K" if self.live else "") + text, flush=True)
