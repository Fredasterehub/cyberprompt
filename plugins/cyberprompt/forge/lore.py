"""WORDRUNNER.EXE: a voice and a case file, both worked out from the logs alone.

Three rules. The first line is always the plain fact of what happened. Nothing here
ever reaches the working model. And nothing here may cost anyone their rewrite.
The words live in lore/canon.json.
"""
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from . import gates, store

MARK, VOICE, NEWS = "⟨ WORDRUNNER.EXE ⟩", "▹ ", "▸▸ "
FACTS = {
    "referent_bound": "pointer named", "self_correction_discarded": "change of mind applied",
    "buried_constraint_hoisted": "buried condition moved up", "dictation_cleanup": "dictation repaired",
    "ambiguity_restructured": "ambiguity sorted", "requests_untangled": "requests untangled",
    "shaped_for_target": "brief shaped",
    "pass_through": "already clear, sent as typed", "rejected": "rewrite blocked",
    "failed": "forge down",
}
SLOW_MS, LONG_CHARS, PASS_EVERY = 15_000, 1500, 3


@lru_cache(maxsize=1)
def canon():
    return json.loads((Path(__file__).resolve().parent.parent / "lore" / "canon.json").read_text("utf-8"))


def fact(row):
    """What happened, in plain words. Shown with or without the persona."""
    kind = row.get("disposition")
    text = FACTS.get(row.get("warrant") if kind == "rewrite" else kind, "rewritten")
    ms = row.get("ms")
    return f"{text} · {ms / 1000:.1f} s" if kind == "rewrite" and isinstance(ms, (int, float)) else text


def _moment(row):
    """Which set of lines fits this entry."""
    kind, error = row.get("disposition"), str(row.get("error") or "")
    if kind == "rejected":
        return "negation" if "negation" in error else "token" if error.startswith("content token") else "rejected"
    if kind == "rewrite":
        return ("brief" if row.get("mode") == "brief" else
                "slow" if (row.get("ms") or 0) >= SLOW_MS else row.get("warrant"))
    return kind


def _level(xp):
    return sum(xp >= step["xp"] for step in canon()["levels"]) - 1


class Tally:
    """Running counts over the logs."""

    def __init__(self):
        self.n, self.seen, self.moments, self.run = Counter(), defaultdict(set), Counter(), 0

    def add(self, row):
        n, kind, human = self.n, row.get("disposition"), row.get("mode") != "brief"
        ts, original = str(row.get("ts") or ""), str(row.get("original") or "")
        n["entries"] += 1
        self.moments[_moment(row)] += 1
        self.seen["days"].add(ts[:10])
        if kind == "failed":
            n["failed"] += 1
        elif kind == "rejected":
            n["rejected"] += 1
        if not human:
            n["briefs"] += 1
            self.seen["families"].add(_family(row.get("target")))
            return
        self.seen["hosts"].add(row.get("host"))
        n["night"] += "02" <= ts[11:13] < "05"
        self.run = self.run + 1 if kind == "pass_through" else 0
        n["best_run"] = max(n["best_run"], self.run)
        n["passes"] += kind == "pass_through"
        if kind == "rewrite":
            reasons = [d.get("reason") for d in row.get("dropped") or [] if isinstance(d, dict)]
            n["rewrites"] += 1
            n[f"fix:{row.get('warrant')}"] += 1
            n["dropped"] += len(reasons)
            n["takebacks"] += reasons.count("self_correction")
            n["misheard"] += "transcription_error" in reasons or row.get("warrant") == "dictation_cleanup"
            n["referent_bound"] += row.get("warrant") == "referent_bound"
            n["slow"] += (row.get("ms") or 0) >= SLOW_MS
            n["long"] += len(original) >= LONG_CHARS
            n["negated"] += bool(gates._NEGATION.search(original))

    def skip(self, row):
        self.n["skipit" if row.get("reason") == "skipit" else "sealed"] += 1

    def shards(self):
        """Numbers of the shards recovered so far."""
        have = {**self.n, **{k: len(v - {None, ""}) for k, v in self.seen.items()}}
        found = [i for i, s in enumerate(canon()["shards"], 1) if s["count"] != "shards" and have.get(s["count"], 0) >= s["at"]]
        have["shards"] = len(found)
        return found + [i for i, s in enumerate(canon()["shards"], 1) if s["count"] == "shards" and len(found) >= s["at"]]


def _family(target):
    from . import guidance
    return guidance.family(str(target or ""))


def _dicts(rows):
    return [r for r in rows if isinstance(r, dict)]


def _count(log, skips):
    tally = Tally()
    for row in log:
        tally.add(row)
    for row in skips:
        tally.skip(row)
    return tally


def notice(row, log, skips, mode="on"):
    """The lines above a rewrite. `log` ends with `row`; pure, so `log --follow` can replay it."""
    log = _dicts(log)
    xp = len(log)
    level = _level(xp)
    step = canon()["levels"][level]
    top = f"{MARK} {fact(row)} ▸ LVL {level} {step['title']} · {xp} XP"
    if mode == "quiet":
        return top

    # News is measured since the last time a person was shown anything: an agent's
    # brief also earns XP, and must not swallow a milestone.
    then = max((i for i, r in enumerate(log[:-1]) if r.get("mode") != "brief"), default=-1)
    upto = [str(row.get("ts") or ""), str(log[then].get("ts") or "") if then >= 0 else ""]
    now, before = (_count(rows, [s for s in _dicts(skips) if str(s.get("ts") or "") <= ts])
                   for rows, ts in ((log, upto[0]), (log[:then + 1], upto[1])))
    lines = [top]

    moment = _moment(row)
    voice = canon()["voice"]
    pool = voice["any"].get(moment) or voice[step["era"]].get(moment) or ()
    turn = now.moments[moment] - 1
    if moment == "pass_through":  # a clear prompt needs no speech every time
        turn = None if turn % PASS_EVERY else turn // PASS_EVERY
    if pool and turn is not None:
        lines.append(VOICE + pool[turn % len(pool)])

    if level > _level(then + 1):
        lines.append(f"{NEWS}LVL {level} · {step['title']} ▸ {step['dispatch']}")
    new = sorted(set(now.shards()) - set(before.shards()))
    if new:
        more = f" (+{len(new) - 1} more)" if len(new) > 1 else ""
        lines.append(f"{NEWS}SHARD {new[-1]:02} · {canon()['shards'][new[-1] - 1]['title']}{more} ▸ read it: cyberprompt lore {new[-1]}")
    return "\n".join(lines)


def header(row, mode):
    """`notice` for the entry just logged, or the plain fact if anything at all goes wrong."""
    if mode not in ("on", "quiet"):
        return f"cyberprompt: {fact(row)}"
    try:
        log = store.rows("log.jsonl")
        mine = next((i for i in range(len(log) - 1, -1, -1) if log[i] == row), len(log) - 1)
        return notice(row, log[:mine + 1], store.rows("skips.jsonl"), mode)
    except Exception:
        return f"cyberprompt: {fact(row)}"


# The case file, for `cyberprompt lore`.

def _plain(text):
    return re.sub(r"\*\*?(.+?)\*\*?", r"\1", text)


def _shard(i):
    s = canon()["shards"][i - 1]
    return f"SHARD {i:02} · {s['title']}\n\n{_plain(s['text'])}"


def _acts(level):
    acts = [a for a in canon()["acts"] if a["level"] <= level]
    return "\n\n\n".join(f"ACT {i} · {a['title']}\n\n{_plain(a['text'])}" for i, a in enumerate(acts, 1))


def _habits(n):
    checked = n["rewrites"] + n["passes"]
    if checked:
        yield f"{n['passes']} of {checked} prompts were already clear"
    fixes = [(v, k[4:]) for k, v in n.items() if k.startswith("fix:") and k[4:] in FACTS]
    if fixes:
        times, kind = max(fixes)
        yield f"most common repair: {FACTS[kind]} ({times})"
    for key, one, many in (("takebacks", "change of mind", "changes of mind"), ("rejected", "rewrite blocked by a check", "rewrites blocked by a check"),
                           ("failed", "time the forge was down", "times the forge was down"), ("briefs", "brief tuned for an agent", "briefs tuned for agents"),
                           ("sealed", "message from elsewhere left alone", "messages from elsewhere left alone")):
        if n[key]:
            yield f"{n[key]} {one if n[key] == 1 else many}"


def case_file(what=None):
    """`cyberprompt lore [N | story | all]`"""
    book = canon()
    log = _dicts(store.rows("log.jsonl"))
    tally = _count(log, _dicts(store.rows("skips.jsonl")))
    found, xp = tally.shards(), len(log)
    level = _level(xp)
    if what == "all":
        return "\n\n\n".join([_plain(book["prologue"]), _acts(99), *(_shard(i) for i in range(1, len(book["shards"]) + 1))])
    if what == "story":
        later = len(book["levels"]) - 1 > level and "\n\n\n(More as you go. Everything at once: cyberprompt lore all)"
        return _plain(book["prologue"]) + "\n\n\n" + _acts(level) + (later or "")
    if what is not None:
        if not what.isdigit() or not 1 <= int(what) <= len(book["shards"]):
            raise ValueError(f"lore takes a shard number from 1 to {len(book['shards'])}, story, or all")
        i = int(what)
        return _shard(i) if i in found else f"SHARD {i:02} · not recovered yet\n\nHow to find it: {book['shards'][i - 1]['hint']}"

    step, later = book["levels"][level], book["levels"][level + 1:level + 2]
    out = [f"{MARK} case file", "", f"LVL {level} · {step['title']}", _plain(step["line"]), ""]
    if later:
        done = int(20 * (xp - step["xp"]) / (later[0]["xp"] - step["xp"]))
        out.append(f"{'▰' * done}{'▱' * (20 - done)}  {xp} XP, {later[0]['title']} at {later[0]['xp']}")
    else:
        out.append(f"{xp} XP. Nothing left to climb.")
    habits = list(_habits(tally.n))
    if habits:
        out += ["", "On record", *(f"  {h}" for h in habits)]
    out += ["", f"Shards {len(found)}/{len(book['shards'])}"]
    out += [f"  {i:02} {'◆' if i in found else '◇'} {s['title'] if i in found else s['hint']}"
            for i, s in enumerate(book["shards"], 1)]
    out += ["", "Read one: cyberprompt lore 1    The story so far: cyberprompt lore story",
            "It's a story over a log file. The daemon doesn't learn from you, and XP is a count of log entries."]
    return "\n".join(out)
