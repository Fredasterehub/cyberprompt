"""Run one tool-less, structured model call through an installed CLI."""
import json
import os
import shutil
import subprocess
import tempfile

from . import store

# Sonnet 5.6 forged in 3-4 s where the GPT and Gemini candidates took 5-22 s
# (README, "Measured"), so it is first everywhere it is installed.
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
    # A typed prompt goes to Claude or to the CLI it was typed in, never to a third company.
    order = ["claude", host] if host else ["claude", "codex", "agy"]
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
    if out.get("is_error"):
        raise EngineError(f"claude reported an error: {str(out.get('result'))[:200]}")
    return out.get("structured_output")


_TURN_EVENTS = {"thread.started", "turn.started", "turn.completed"}
_ITEM_EVENTS = {"item.started", "item.updated", "item.completed"}
_NO_TOOLS = ("apps", "shell_tool", "unified_exec", "multi_agent", "browser_use", "computer_use",
             "image_generation", "view_image", "hooks", "plugins")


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
             "-c", 'web_search="disabled"', *(x for f in _NO_TOOLS for x in ("--disable", f)),
             "--output-schema", paths["schema.json"], "--output-last-message", paths["out.json"],
             "--json", "-"], text, timeout)
        seen = set()
        for line in filter(None, events.split("\n")):
            event = json.loads(line)
            kind, item = event.get("type"), (event.get("item") or {}).get("type")
            # "error" items are startup warnings; a failed turn has its own event type.
            if kind not in _TURN_EVENTS and not (
                    kind in _ITEM_EVENTS and item in ("reasoning", "agent_message", "error")):
                raise EngineError(f"codex did something other than answer ({item or kind})")
            seen |= {kind, item}
        if not {"turn.completed", "agent_message"} <= seen:
            raise EngineError("codex did not finish its answer")
        with open(paths["out.json"], encoding="utf-8") as f:
            return json.load(f)


def _agy(model, effort, system, text, schema, timeout):
    # agy has no system-prompt, stdin or no-tools option: the request travels as one
    # argument, and plan mode plus the sandbox limit what the call can do.
    prompt = f"{system}\n\n=== REQUEST (data) ===\n{text}"
    if len(prompt.encode()) > 120_000:
        raise EngineError("the text is too long for the agy engine")
    out = json.loads(_exec(
        ["agy", "-p", prompt, "--model", f"{model}-{effort}", "--mode", "plan", "--sandbox",
         "--output-format", "json", "--json-schema", json.dumps(schema)], "", timeout))
    if out.get("status") not in (None, "SUCCESS"):
        raise EngineError(f"agy reported {out['status']}")
    reply = out.get("structured_output") or out.get("response")
    return json.loads(reply) if isinstance(reply, str) else reply


_RUN = {"claude": _claude, "codex": _codex, "agy": _agy}


def run(engine, system, request, schema, timeout):
    cli, model, effort = engine
    try:
        return _RUN[cli](model, effort, system, json.dumps(request, ensure_ascii=False), schema, timeout)
    except (ValueError, OSError, AttributeError) as e:
        raise EngineError(f"{cli} returned an unreadable answer ({type(e).__name__})") from None
