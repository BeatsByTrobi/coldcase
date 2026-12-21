"""Run the dashboard in the background, starting when you log in.

Linux uses systemd, macOS uses launchd and Windows uses the per-user Run key.
None of them needs administrator rights.
"""
import os
import plistlib
import subprocess
import sys
import zipfile
from pathlib import Path

from .projects import home

NAME = "coldcase-dashboard"
LABEL = "dev.coldcase.dashboard"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class ServiceError(Exception):
    pass


def command(port):
    """How to start this same copy of Coldcase again."""
    program = Path(sys.argv[0]).resolve()
    if program.is_file() and zipfile.is_zipfile(program):  # the installed single file
        start = [str(program)]
    else:
        start = ["-m", "coldcase"]
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    if sys.platform == "win32" and windowless.exists():
        python = windowless
    return [str(python), *start, "dashboard", "--service", "--port", str(port)]


def _run(*args, check=True):
    try:
        proc = subprocess.run(args, capture_output=True, text=True)
    except FileNotFoundError:
        raise ServiceError(f"{args[0]} isn't available on this system. "
                           "Run `coldcase dashboard` yourself, or use Docker.")
    if check and proc.returncode:
        raise ServiceError(f"{' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.returncode


# --- Linux ---------------------------------------------------------------

def _root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def unit_path():
    if _root():
        return Path("/etc/systemd/system") / f"{NAME}.service"
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / "systemd" / "user" / f"{NAME}.service"


def _quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def unit_text(args, path_env, root):
    return ("[Unit]\nDescription=Coldcase dashboard\n\n[Service]\n"
            f"ExecStart={' '.join(_quote(a).replace('$', '$$') for a in args)}\n"
            f"Environment={_quote('PATH=' + path_env)}\n"
            "Restart=on-failure\nNoNewPrivileges=true\n\n"
            f"[Install]\nWantedBy={'multi-user' if root else 'default'}.target\n")


def _systemctl(*args, check=True):
    return _run("systemctl", *([] if _root() else ["--user"]), *args, check=check)


# --- macOS ---------------------------------------------------------------

def plist_path():
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _domain():
    return f"gui/{os.getuid()}"


# --- all three -----------------------------------------------------------

def installed():
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                winreg.QueryValueEx(key, NAME)
            return True
        except OSError:
            return False
    return (plist_path() if sys.platform == "darwin" else unit_path()).exists()


def install(port):
    args, path_env = command(port), os.environ.get("PATH", os.defpath)
    stop()
    if sys.platform == "win32":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(args))
    elif sys.platform == "darwin":
        plist_path().parent.mkdir(parents=True, exist_ok=True)
        plist_path().write_bytes(plistlib.dumps({
            "Label": LABEL, "ProgramArguments": args, "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "EnvironmentVariables": {"PATH": path_env}}))
    else:
        _systemctl("--version")  # fail before writing anything
        unit_path().parent.mkdir(parents=True, exist_ok=True)
        unit_path().write_text(unit_text(args, path_env, _root()), encoding="utf-8")
    try:
        start(port)
    except ServiceError:
        uninstall()
        raise


def start(port=None):
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            line = winreg.QueryValueEx(key, NAME)[0]
        stop_file().unlink(missing_ok=True)
        subprocess.Popen(line, close_fds=True, creationflags=subprocess.DETACHED_PROCESS
                         | subprocess.CREATE_NEW_PROCESS_GROUP)
    elif sys.platform == "darwin":
        _run("launchctl", "bootstrap", _domain(), str(plist_path()))
    else:
        _systemctl("daemon-reload")
        _systemctl("enable", NAME)
        _systemctl("restart", NAME)


def stop_file():
    return home() / "dashboard.stop"


def stop():
    """Stop a running copy. Fine to call when nothing is installed."""
    if not installed():
        return
    if sys.platform == "win32":
        import time
        home().mkdir(parents=True, exist_ok=True)
        stop_file().write_text("stop")  # the background copy watches for this
        time.sleep(2)
    elif sys.platform == "darwin":
        _run("launchctl", "bootout", f"{_domain()}/{LABEL}", check=False)
    else:
        _systemctl("stop", NAME, check=False)


def uninstall():
    if not installed():
        return False
    stop()
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, NAME)
    elif sys.platform == "darwin":
        plist_path().unlink()
    else:
        _systemctl("disable", NAME, check=False)
        unit_path().unlink()
        _systemctl("daemon-reload", check=False)
    return True
