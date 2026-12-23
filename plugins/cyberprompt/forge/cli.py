"""Command line: the three hooks, the forge for agents, and the switches."""
import argparse
import json
import os
import re
import sys
import time

from . import VERSION, core, engines, guidance, hosts, lore, provenance, store


_COMMAND = re.compile(r"\s*(?:!|/[\w:.-]+(?:\s|$))")  # "/name ..." is a command, "/srv/app is down" is not
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _say(host, **kw):
    print(json.dumps(hosts.reply(host, **kw), ensure_ascii=False))


def _quiet(host):
    if host == "agy":  # agy expects a JSON object even when there is nothing to say
        print("{}")


def _hook(host):
    if os.environ.get("CYBERPROMPT_BUSY") or not store.enabled(host):
        return _quiet(host)
    payload = json.load(sys.stdin)
    prompt = payload.get("prompt") or payload.get("lastUserInput") or ""
    if not prompt.strip():
        return _quiet(host)
    path = payload.get("transcript_path") or payload.get("transcriptPath")
    rows = hosts.transcript(path)
    if host == "agy" and not hosts.is_new_agy_turn(payload, rows):
        return _quiet(host)
    session = payload.get("session_id") or payload.get("conversationId")
    source = (hosts.first_row(path).get("payload") or {}).get("source") if host == "codex" else None
    proc = provenance.host_process(host)
    reason = provenance.machine_reason(
        host, prompt, payload=payload, env=os.environ, transcript=rows,
        source=source if isinstance(source, str) else None, proc=proc)
    if reason:
        store.append("skips.jsonl", {"host": host, "session": session, "reason": reason, "chars": len(prompt)})
        return _quiet(host)

    if _COMMAND.match(prompt):
        return _quiet(host)
    if core.wants_skip(prompt):
        store.append("skips.jsonl", {"host": host, "session": session, "reason": "skipit", "chars": len(prompt)})
        return _say(host, notice="cyberprompt: skipit — this prompt goes through as typed.")
    cfg = store.config()
    if len(core.clean(prompt)) < int(cfg["MIN_CHARS"]):
        return _quiet(host)

    result = core.forge(prompt, hosts.target_model(host, payload, rows, proc["argv"] if proc else ()), mode="human", host=host, cfg=cfg,
                        background=hosts.history(host, rows, prompt, int(cfg["HISTORY_TURNS"])))
    context, whole = core.advisory(result) if result["disposition"] == "rewrite" else (None, False)
    if result["disposition"] == "rewrite" and context is None:
        result.update(disposition="rejected", error="the advisory is too long to deliver")
    row = core.record(result, session)
    guidance.refresh_in_background(int(cfg["GUIDANCE_DAYS"]))

    top = lore.header(row, cfg["LORE"], news=host != "agy")  # agy draws no notice: `log --follow` tells it
    if context:
        shown = result["text"] if whole else "(rewrite too long to include: the model received your quoted requests and conditions only)"
        return _say(host, context=context, notice=f"{top}\n---\n{shown[:8000]}\n▸ skipit to bypass")
    if result["disposition"] == "pass_through":
        return _say(host, notice=top)
    why = f"cyberprompt: {result['error']} — original prompt used unchanged."
    _say(host, notice=f"{top}\n{why}" if cfg["LORE"] in ("on", "quiet") else why)


def cmd_hook(args):
    try:
        _hook(args.host)
    except Exception as e:  # a broken forge must never cost anyone their prompt
        try:
            store.append("error.log", {"host": args.host, "error": repr(e)})
        except OSError:
            pass
        why = str(e) if type(e) is ValueError else f"internal error ({type(e).__name__})"
        _say(args.host, notice=f"cyberprompt: {why} — original prompt used unchanged.")
    return 0


def cmd_forge(args):
    raw = open(args.file, "rb").read() if args.file else sys.stdin.buffer.read()
    text = raw.decode("utf-8")
    if not text.strip():
        print("cyberprompt: the brief is empty", file=sys.stderr)
        return 2
    if not guidance.family(args.target):
        print(f"cyberprompt: cannot tell which family {args.target!r} belongs to; name a Claude, GPT or Gemini model",
              file=sys.stderr)
        return 2
    engine = engines.parse(args.engine) if args.engine else None
    result = {"disposition": "failed", "target": args.target, "engine": None, "ms": 0, "text": text}
    try:
        cfg = store.config()
        result = core.forge(text, args.target, mode="brief", cfg=cfg, engine=engine)
        core.record(result)
        guidance.refresh_in_background(int(cfg["GUIDANCE_DAYS"]))
    except Exception as e:  # the caller still gets a usable brief
        result.setdefault("error", str(e) or type(e).__name__)
        print(f"cyberprompt: {type(e).__name__}: {e}", file=sys.stderr)
    ok = result["disposition"] in ("rewrite", "pass_through")
    dropped = result["output"]["dropped"] if ok else []
    if args.json:
        keys = ("disposition", "target", "engine", "ms", "error", "text")
        print(json.dumps({**{k: result.get(k) for k in keys}, "dropped": dropped}, ensure_ascii=False))
    else:
        forged = result["disposition"] == "rewrite"
        sys.stdout.buffer.write((result["text"].rstrip("\n") + "\n").encode() if forged else raw)
        sys.stdout.flush()
        state = {"rewrite": "forged", "pass_through": "already fits, unchanged"}.get(
            result["disposition"], f"UNCHANGED, {result.get('error')}")
        print(f"cyberprompt: {state} for {args.target} ({result['engine']}, {result['ms'] / 1000:.1f} s)", file=sys.stderr)
        for d in dropped:
            print(f"  removed ({d['reason']}): {d['source_quote']}", file=sys.stderr)
    return 0 if ok or not args.strict else 3


def cmd_switch(args):
    for host in args.hosts or store.HOSTS:
        store.switch(host, args.command == "on")
    return cmd_status(args)


def cmd_status(_args):
    print(f"cyberprompt {VERSION}  ({store.home()})")
    for host in store.HOSTS:
        options = engines.candidates(host, store.config())
        print(f"  {host:7}{'on ' if store.enabled(host) else 'off'}  forge: "
              + (" then ".join("/".join(o) for o in options) or "none installed"))
    log = store.rows("log.jsonl")
    print(f"  {len(log)} forged or checked, {len(store.rows('skips.jsonl'))} left alone")
    for fam in guidance.FAMILIES:
        g = guidance.load(fam)
        last = guidance.last_result(fam)
        print(f"  guidance {fam:7}" + (f"{g['captured'][:10]}, {len(g['rules'])} rules" if g else "missing")
              + (f"; last check {last}" if last else ""))
    return 0


def _follow():
    """Show each rewrite as it lands, for CLIs that do not draw hook notices (agy)."""
    seen, mode = len(store.rows("log.jsonl")), store.config()["LORE"]
    print("cyberprompt: waiting for the next prompt (Ctrl+C to stop)", flush=True)
    while True:
        rows = store.rows("log.jsonl")
        for r in rows[seen:]:
            print(f"\n{r['ts'][11:19]} {r['host'] or 'agent'} → {r['target']}\n{lore.header(r, mode, news=r['host'] == 'agy')}\n"
                  + _CONTROL.sub("", r["optimized"] or r["error"] or "used as typed"), flush=True)
        seen = len(rows)
        time.sleep(1)


def cmd_log(args):
    if args.follow:
        try:
            _follow()
        except KeyboardInterrupt:
            return 0
    for r in store.rows("skips.jsonl" if args.skips else "log.jsonl", args.count):
        print(json.dumps(r, ensure_ascii=False, indent=None if args.skips else 1))
    return 0


def cmd_lore(args):
    print(lore.case_file(args.what))
    return 0


def cmd_guidance(args):
    if args.action == "show":
        for t in args.names or guidance.FAMILIES:
            print(guidance.text_for(t) or f"no guidance for {t}", end="\n\n")
        return 0
    days = int(store.config()["GUIDANCE_DAYS"]) if args.due else None
    names = args.names or guidance.FAMILIES
    if set(names) - set(guidance.FAMILIES):
        print(f"cyberprompt: families are {', '.join(guidance.FAMILIES)}", file=sys.stderr)
        return 2
    results = guidance.refresh_all(names, args.force, engines.parse(args.engine) if args.engine else None, days)
    for fam, text in results.items():
        print(f"{fam}: {text}")
    return 1 if any(t.startswith("failed") for t in results.values()) else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="cyberprompt", description="A prompt forge for Claude Code, Codex and agy.")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("forge", help="tune a brief for a model; brief on stdin, result on stdout")
    s.add_argument("--for", dest="target", required=True, metavar="MODEL", help="e.g. gpt-6.2-sol, opus, gemini-4-neon")
    s.add_argument("--file", help="read the brief from a file instead of stdin")
    s.add_argument("--engine", metavar="CLI[/MODEL[/EFFORT]]", help="forge with this instead of the configured engine")
    s.add_argument("--json", action="store_true", help="print the result and what was removed as JSON")
    s.add_argument("--strict", action="store_true", help="exit 3 when the brief could not be forged")
    s.set_defaults(run=cmd_forge)
    for name in ("on", "off"):
        s = sub.add_parser(name, help=f"turn automatic forging {name} (all three, or the ones named)")
        s.add_argument("hosts", nargs="*", metavar="{claude,codex,agy}")
        s.set_defaults(run=cmd_switch)
    sub.add_parser("status", help="switches, engines and guidance dates").set_defaults(run=cmd_status)
    s = sub.add_parser("log", help="recent rewrites, or prompts left alone and why")
    s.add_argument("count", nargs="?", type=int, default=3)
    s.add_argument("--skips", action="store_true", help="prompts left alone, and why")
    s.add_argument("--follow", action="store_true", help="show each rewrite as it happens")
    s.set_defaults(run=cmd_log)
    s = sub.add_parser("lore", help="WORDRUNNER.EXE's case file: your level, and the story recovered so far")
    s.add_argument("what", nargs="?", metavar="N|story|all", help="one shard, the story so far, or everything (spoilers)")
    s.set_defaults(run=cmd_lore)
    s = sub.add_parser("guidance", help="show or refresh the per-family prompting guidance")
    s.add_argument("action", choices=("show", "refresh"))
    s.add_argument("names", nargs="*", help="families, or model names with show")
    s.add_argument("--due", action="store_true", help="only families whose weekly check is due")
    s.add_argument("--force", action="store_true", help="rebuild even if the official pages did not change")
    s.add_argument("--engine", metavar="CLI[/MODEL[/EFFORT]]")
    s.set_defaults(run=cmd_guidance)
    s = sub.add_parser("hook", help="internal: called by the CLIs")
    s.add_argument("host", choices=store.HOSTS)
    s.set_defaults(run=cmd_hook)
    args = p.parse_args(argv)
    bad = set(getattr(args, "hosts", [])) - set(store.HOSTS)
    if bad:
        p.error(f"unknown CLI: {', '.join(sorted(bad))}")
    try:
        return args.run(args)
    except (ValueError, OSError) as e:
        print(f"cyberprompt: {e}", file=sys.stderr)
        return 2
