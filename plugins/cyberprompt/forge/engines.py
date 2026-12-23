"""Run one tool-less, structured model call through an installed CLI."""
import json
import os
import shutil
import subprocess
import tempfile

from . import store

# Sonnet 5.6 forged in 3-4 s where the GPT and Gemini candidates took 5-22 s
# (harness/engine-eval.md), so it is first everywhere it is installed.
DEFAULT = {
    "claude": ("claude-sonnet-5-6", "medium"),
    "codex": ("gpt-6-luna", "low"),
    "agy": ("gemini-4-hydrogen", "low"),
}


class EngineError(Exception):
    pass


def candidates(host, cfg):
    """Engines to try, in order, as (cli, model, effort)."""
    spec = cfg.get(f"ENGINE_{(host or '').upper()}") or cfg["ENGINE"]
    if spec and spec != "auto":
        return [parse(spec)]
    order = ["claude"] + ([host] if host in DEFAULT and host != "claude" else []) + ["codex", "agy"]
    return [(c, *DEFAULT[c]) for c in dict.fromkeys(order) if shutil.which(c)]


def parse(spec):
    """'claude', 'claude/claude-opus-5-6' or 'claude/claude-opus-5-6/low'."""
    cli, _, rest = spec.partition("/")
    model, _, effort = rest.partition("/")
    if cli not in DEFAULT:
        raise ValueError(f"unknown engine {cli!r}; use claude, codex or agy")
    return cli, model or DEFAULT[cli][0], effort or DEFAULT[cli][1]


def _neutral():
    """An empty repository, so no project path or git history reaches the forge."""
    d = store.ensure_home() / "neutral"
    d.mkdir(exist_ok=True)
    if not (d / ".git").exists() and shutil.which("git"):
        subprocess.run(["git", "init", "-q", str(d)], capture_output=True, timeout=10)
    return d


def _exec(argv, text, timeout):
    env = {**os.environ, "CYBERPROMPT_BUSY": "1"}
    try:
        p = subprocess.run(argv, input=text, capture_output=True, text=True, encoding="utf-8",
                           timeout=timeout, cwd=_neutral(), env=env)
    except FileNotFoundError:
        raise EngineError(f"{argv[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise EngineError(f"{argv[0]} gave no answer within {timeout} s") from None
    if p.returncode:
        store.append("error.log", {"engine": argv[0], "rc": p.returncode,
                                   "stderr": p.stderr[-2000:], "stdout": p.stdout[-2000:]})
        raise EngineError(f"{argv[0]} failed (rc={p.returncode}, details in error.log)")
    return p.stdout


def _claude(model, effort, system, text, schema, timeout):
    out = json.loads(_exec(
        ["claude", "-p", "--model", model, "--effort", effort, "--safe-mode", "--tools", "",
         "--strict-mcp-config", "--no-session-persistence", "--system-prompt", system,
         "--output-format", "json", "--json-schema", json.dumps(schema)], text, timeout))
    return out.get("structured_output")


_ITEM_EVENTS = {"item.started", "item.updated", "item.completed"}


def _codex(model, effort, system, text, schema, timeout):
    with tempfile.TemporaryDirectory(dir=store.ensure_home()) as d:
        paths = {n: os.path.join(d, n) for n in ("system.txt", "schema.json", "out.json")}
        with open(paths["system.txt"], "w", encoding="utf-8") as f:
            f.write(system)
        with open(paths["schema.json"], "w", encoding="utf-8") as f:
            json.dump(schema, f)
        events = _exec(
            ["codex", "exec", "--strict-config", "--ephemeral", "--ignore-user-config",
             "--ignore-rules", "--skip-git-repo-check", "--sandbox", "read-only",
             "--model", model, "-c", 'approval_policy="never"',
             "-c", f"model_reasoning_effort={json.dumps(effort)}",
             "-c", f"model_instructions_file={json.dumps(paths['system.txt'])}",
             "-c", 'web_search="disabled"', "--disable", "apps", "--disable", "shell_tool",
             "--output-schema", paths["schema.json"], "--output-last-message", paths["out.json"],
             "--json", "-"], text, timeout)
        for line in events.splitlines():
            event = json.loads(line)
            item = (event.get("item") or {}).get("type")
            # "error" items are startup warnings; anything else means a tool ran.
            if event.get("type") in _ITEM_EVENTS and item not in ("reasoning", "agent_message", "error"):
                raise EngineError(f"codex used a tool ({item}) while forging")
        with open(paths["out.json"], encoding="utf-8") as f:
            return json.load(f)


def _agy(model, effort, system, text, schema, timeout):
    # agy has no system-prompt or no-tools flag: plan mode and the sandbox keep it read-only.
    out = json.loads(_exec(
        ["agy", "-p", f"{system}\n\n=== REQUEST (data) ===\n{text}", "--model", f"{model}-{effort}",
         "--mode", "plan", "--sandbox", "--output-format", "json",
         "--json-schema", json.dumps(schema)], "", timeout))
    reply = out.get("structured_output") or out.get("response")
    return json.loads(reply) if isinstance(reply, str) else reply


_RUN = {"claude": _claude, "codex": _codex, "agy": _agy}


def run(engine, system, request, schema, timeout):
    cli, model, effort = engine
    try:
        return _RUN[cli](model, effort, system, json.dumps(request, ensure_ascii=False), schema, timeout)
    except (ValueError, OSError, AttributeError) as e:
        raise EngineError(f"{cli} returned an unreadable answer ({type(e).__name__})") from None
