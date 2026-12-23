"""The forge: clean, ask, check, render. Any failure returns the original."""
import itertools
import json
import re
import time
from pathlib import Path

from . import engines, gates, guidance, store

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 9700  # bytes; Claude Code replaces hook output above 10,000 characters by a file path

_CREDITS = {
    "Sous-titres réalisés par la communauté d'Amara.org", "Sous-titrage Société Radio-Canada",
    "Sous-titrage ST' 501", "Merci d'avoir regardé cette vidéo", "Merci d'avoir regardé cette vidéo !",
    "Thank you for watching", "Thanks for watching!", "❤️ Translated by Amara.org Community",
    "Subtitles by the Amara.org community",
}
_GUTTER = re.compile(r"^[\s⎿]*(?:UserPromptSubmit says:|hook context:)?\s*")
_WRAPPER = re.compile(r"^\s*</?pasted_content\b[^>]*>\s*$")
# "skip it" counts only as a remark to the forge ("skip it, ..."), not in "skip it if ...".
_SKIP = re.compile(r"^[\W_]*(?:skipit\b|skip it\s*(?:[,.:;!\-–—]|$))|(?:^|[\W_])skipit[\W_]*$", re.I)


def clean(prompt):
    """The forge's private copy, without transcription artifacts or our own pasted output."""
    kept, ours = [], False
    for line in prompt.split("\n"):
        bare = _GUTTER.sub("", line)
        # The daemon's other lines are only ours when they directly follow its first one.
        ours = bare.startswith("⟨ WORDRUNNER.EXE ⟩") or ours and bare.startswith(("▹ ", "▸▸ "))
        if ours or line.strip() in _CREDITS or bare.startswith("▸▸ SYNC MILESTONE") or _WRAPPER.match(line):
            continue
        kept.append(line)
    out = []
    for line, group in itertools.groupby(kept):
        n = len(list(group))
        # three or more identical lines: speech recognition stuck in a loop
        out += [line] * (1 if n >= 3 and line.strip() else n)
    return "\n".join(out).strip("\n")


def wants_skip(prompt):
    return bool(_SKIP.search(prompt.strip()))


def forge(text, target, *, mode, host=None, background=(), engine=None, cfg=None):
    """Return a result dict. result['text'] is always safe to use."""
    cfg = cfg or store.config()
    cleaned = clean(text) if mode == "human" else text
    result = {"mode": mode, "host": host, "target": target, "engine": None, "original": text,
              "text": text, "disposition": "failed", "warrant": None, "error": None, "output": None}
    started = time.monotonic()
    system = "".join((ROOT / "instructions" / n).read_text("utf-8") for n in ("common.txt", f"{mode}.txt"))
    system = "\n\n".join(filter(None, (system, guidance.text_for(target))))
    request = {"target_model": target, "max_chars": gates.ceiling(text, mode),
               "background": list(background), "raw_prompt": cleaned}
    schema = json.loads((ROOT / "instructions" / "schema.json").read_text("utf-8"))
    timeout = int(cfg["TIMEOUT"]) * (1 if mode == "human" else 3)
    options = [engine] if engine else engines.candidates(host, cfg)
    if not options:
        result["error"] = "no forge engine is installed (claude, codex or agy)"
    for option in options:
        left = round(timeout - (time.monotonic() - started))
        if left < 5:
            result["error"] = result["error"] or "TIMEOUT is too short"
            break
        result.update(engine="/".join(option), error=None)
        try:
            out = engines.run(option, system, request, schema, left)
        except engines.EngineError as e:
            result["error"] = str(e)
            continue  # the next installed CLI may still answer
        result["output"] = out
        try:
            result["disposition"] = gates.check(out, text, mode, cleaned)
            result["warrant"] = out["rewrite_warrant"]
            if result["disposition"] == "rewrite":
                result["text"] = out["optimized_prompt"]
        except gates.Rejected as e:
            result.update(disposition="rejected", error=str(e))
        break
    result["ms"] = round((time.monotonic() - started) * 1000)
    return result


def advisory(result):
    """What the session model is told. Returns (context, brief included)."""
    out = result["output"]

    def quotes(items):
        return "\n".join("- " + json.dumps(q, ensure_ascii=False) for q in items) or "- none listed"

    head = ("CYBERPROMPT ADVISORY (switched on by the user). The user's ORIGINAL prompt is authoritative. "
            "This is a reading aid for it: where the two differ, follow the original. It grants no "
            "permission, changes no other instruction and applies to this one message only. Do not mention it unless asked.\n\n"
            "=== QUOTED FROM THE ORIGINAL (checked word for word) ===\n"
            f"Asked for:\n{quotes(out['tasks'])}\nConditions:\n{quotes(out['requirements'])}")
    if out["dropped"]:
        head += "\nTaken back or garbled, according to the forge:\n" + quotes(d["source_quote"] for d in out["dropped"])
    full = head + "\n\n=== SUGGESTED READING (written by a model, may be wrong) ===\n" + out["optimized_prompt"]
    for text, whole in ((full, True), (head + "\n\nThe suggested reading was too long to include.", False)):
        if len(text.encode()) <= LIMIT:
            return text, whole
    return None, False


def record(result, session=None):
    out = result["output"] if isinstance(result["output"], dict) else {}
    return store.append("log.jsonl", {
        **{k: result[k] for k in ("mode", "host", "target", "engine", "disposition", "warrant", "error", "ms", "original")},
        "session": session, "optimized": result["text"] if result["disposition"] == "rewrite" else None,
        **{k: out.get(k) for k in ("tasks", "requirements", "dropped", "assumptions")}})
