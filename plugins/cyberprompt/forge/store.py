"""Settings, switches and logs. Everything lives in one folder per person."""
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: appends are small and rare enough to go unlocked
    fcntl = None

HOSTS = ("claude", "codex", "agy")
DEFAULTS = {
    "ENGINE": "auto", "ENGINE_CLAUDE": "", "ENGINE_CODEX": "", "ENGINE_AGY": "",
    "MIN_CHARS": "80", "TIMEOUT": "60", "HISTORY_TURNS": "4", "GUIDANCE_DAYS": "7", "LORE": "on",
}


def home():
    return Path(os.environ.get("CYBERPROMPT_HOME") or Path.home() / ".cyberprompt")


def ensure_home():
    os.umask(0o077)
    home().mkdir(parents=True, exist_ok=True)
    return home()


def config():
    """KEY=value lines, read as data and never executed. Unknown keys are ignored."""
    values = dict(DEFAULTS)
    try:
        lines = (home() / "config").read_text("utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        key, eq, value = line.partition("=")
        if eq and key.strip() in DEFAULTS:
            values[key.strip()] = value.split(" #")[0].strip()
    for key in ("MIN_CHARS", "TIMEOUT", "HISTORY_TURNS", "GUIDANCE_DAYS"):
        if not values[key].isdigit():
            raise ValueError(f"{key} in the config must be a whole number")
    return values


def enabled(host):
    return (home() / f"enabled.{host}").exists()


def switch(host, on):
    flag = ensure_home() / f"enabled.{host}"
    flag.touch() if on else flag.unlink(missing_ok=True)


@contextmanager
def locked(name, wait=True):
    """Yield True while holding the lock, False if it is taken and wait is False."""
    with open(ensure_home() / name, "a") as f:
        if fcntl:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError:
                yield False
                return
        yield True


def append(name, row):
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **row}
    with locked(".log.lock"), open(home() / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def rows(name, last=None):
    try:
        lines = (home() / name).read_text("utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(x) for x in (lines[-last:] if last else lines)]
