"""Decide whether a person typed the prompt a hook just received.

No CLI says so. Observed on Claude Code 2.1.357, Codex 0.179 and agy 1.6.3:
Claude labels an agent's message "typed / human", and a first task given on the
command line reaches all three hooks with no tag at all. So a prompt is treated
as typed only when it came through an interactive window AND nothing marks it as
a machine's: a tag in the text, a launch argument, or a schedule. Whatever cannot
be shown to come from such a window is left alone.
"""
import json
import os
import re
import subprocess

# Whole-prompt markers: machine turns that always open with their tag.
_OPENING = re.compile(
    r"\s*(?:<(?:task-notification|teammate-message|cross-session-message|agent-message|"
    r"channel|ticks?|scheduled-task|system-|command-|local-command|environment_context)"
    r"|\[SYSTEM NOTIFICATION|\[Request interrupted|Another Claude session sent\b|Caveat: The messages below"
    r"|This session is being continued)"
)
# A Herdr message counts wherever it sits: Claude wraps long ones in
# <pasted_content>, and Herdr can append one to a half-typed draft ("han<hc ...").
_HERDR = re.compile(r"<hc(?:\s+from=\"[^\"\n]*\"[^>\n]*)?>.*?</hc>|^\s*<hc[\s>]|<hc\s+from=\"[^\"\n]*\"[^>\n]*>", re.S)

_HOST_NAMES = {"claude": ("claude",), "codex": ("codex",), "agy": ("agy", "antigravity")}
_PRINT_FLAGS = {
    "claude": re.compile(r"^(?:-p|--print)$"),
    "agy": re.compile(r"^--?(?:p|print|prompt)(?:=.*)?$"),
}
_HEADLESS_COMMANDS = {
    "codex": {"exec", "e", "review", "mcp-server"},
    "agy": {"acp"},
    "claude": set(),
}


def machine_tag(text):
    """Name the machine tag a prompt carries, or None."""
    if _HERDR.search(text):
        return "herdr"
    m = _OPENING.match(text)
    return m.group(0).strip(" \t\r\n<[:").lower().replace(" ", "-") if m else None


def _process(pid):
    """(parent pid, has a terminal, argv) for one process, or None."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            fields = f.read().rpartition(")")[2].split()
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            argv = f.read().decode("utf-8", "replace").split("\0")
        return int(fields[1]), fields[4] != "0", argv[:-1] if argv[-1:] == [""] else argv
    except (OSError, ValueError, IndexError):
        pass
    try:  # no /proc (macOS): ps joins the arguments into one string
        out = subprocess.run(["ps", "-ww", "-o", "ppid=,tty=,args=", "-p", str(pid)],
                             capture_output=True, text=True, timeout=3).stdout.strip()
        ppid, tty, args = out.split(None, 2)
        return int(ppid), "?" not in tty, args.split(" ")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _is_host(host, argv):
    # argv[0] is the CLI itself, or an interpreter running it (node .../codex).
    for arg in argv[:2]:
        base = os.path.basename(arg)
        if base in _HOST_NAMES[host] or f"/{host}/versions/" in arg:
            return True
    return False


def host_process(host, pid=None):
    """The nearest ancestor that is the CLI which fired this hook."""
    pid = pid or os.getppid()
    for _ in range(12):
        p = _process(pid)
        if p is None:
            return None
        if _is_host(host, p[2]):
            return {"pid": pid, "tty": p[1], "argv": p[2]}
        pid = p[0]
        if pid <= 1:
            return None
    return None


def _other_host_processes(host):
    try:
        pids = [int(d) for d in os.listdir("/proc") if d.isdigit()]
    except OSError:
        return
    for pid in pids:
        p = _process(pid)
        if p and _is_host(host, p[2]):
            yield p[2]


def _squash(text):
    return " ".join(text.split())


def in_arguments(prompt, argv):
    """True when the prompt was handed to the CLI on its command line."""
    want = _squash(prompt)
    if not want:
        return False
    if any(_squash(a) == want for a in argv[1:]):
        return True
    # ps output and unquoted launches split the prompt over several arguments.
    return len(want) >= 20 and want in _squash(" ".join(argv[1:]))


def _interactive(host, proc, env, source):
    """None when an interactive window is behind this prompt, else what is."""
    if host == "claude" and (env.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")
                             or env.get("CLAUDE_CODE_SESSION_ATTENDED") == "0"):
        return "headless"
    if not proc:
        return "unverified"
    args = proc["argv"][1:]
    if host == "codex" and "app-server" in args:
        # Windows share one background server; Codex records who opened the session.
        return None if source == "cli" else "headless" if source == "exec" else "unverified"
    flag = _PRINT_FLAGS.get(host)
    if any(a in _HEADLESS_COMMANDS[host] or (flag and flag.match(a)) for a in args):
        return "headless"
    return None if proc["tty"] else "unverified"


def scheduled(prompt, transcript, cwd):
    """True when this text was queued by a scheduler rather than typed now."""
    want = _squash(prompt)
    try:
        with open(os.path.join(cwd or ".", ".claude", "scheduled_tasks.json")) as f:
            tasks = json.load(f)
        tasks = tasks.get("tasks", []) if isinstance(tasks, dict) else tasks
        if any(_squash(str(t.get("prompt", ""))) == want for t in tasks if isinstance(t, dict)):
            return True
    except (OSError, ValueError, AttributeError):
        pass
    for row in transcript:
        if row.get("type") != "assistant":
            continue
        content = (row.get("message") or {}).get("content")
        for item in content if isinstance(content, list) else []:
            if (isinstance(item, dict) and item.get("name") in ("CronCreate", "ScheduleWakeup")
                    and _squash(str((item.get("input") or {}).get("prompt", ""))) == want):
                return True
    return False


def machine_reason(host, prompt, *, payload, env, transcript=(), source=None, proc=None):
    """Why this prompt must pass through untouched, or None if a person typed it."""
    if payload.get("agent_id"):
        return "subagent"
    root = payload.get("rootConversationId")
    if root and root != payload.get("conversationId"):
        return "subagent"
    tag = machine_tag(prompt)
    if tag:
        return f"tag:{tag}"
    machine = _interactive(host, proc, env, source)
    if machine:
        return machine
    if in_arguments(prompt, proc["argv"]) or (not proc["tty"] and any(
            in_arguments(prompt, argv) for argv in _other_host_processes(host))):
        return "launch-argument"
    if host == "claude" and scheduled(prompt, transcript, payload.get("cwd")):
        return "scheduled"
    return None
