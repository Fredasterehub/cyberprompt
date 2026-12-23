"""Per-family prompting guidance that keeps itself current.

Official vendor pages are fetched and hashed. Only when they changed does a model
distill them again, and every rule it writes must carry a quote that is really on
the page. If anything fails, the previous guidance stays in use.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from . import engines, store

ROOT = Path(__file__).resolve().parent.parent
FAMILIES = ("claude", "gpt", "gemini")
_NAMES = (
    ("claude", re.compile(r"claude|fable|mythos|opus|sonnet|haiku", re.I)),
    ("gemini", re.compile(r"gemini|neon|carbon|hydrogen|argon|helium|flash|\bagy\b", re.I)),
    ("gpt", re.compile(r"gpt|codex|astra|\bsol\b|luna|terra|openai|\bo\d\b", re.I)),
)
_LINES = re.compile(r"fable|mythos|opus|sonnet|haiku|neon|carbon|hydrogen|argon|helium|flash|astra|sol|luna|terra", re.I)
MIN_RULES, MAX_PAGE, MAX_CHARS = 8, 160_000, 7000
_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["rules"],
    "properties": {"rules": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["applies_to", "rule", "source_quote", "source_url"],
        "properties": {k: {"type": "string"} for k in ("applies_to", "rule", "source_quote", "source_url")},
    }}},
}


def family(model):
    model = (model or "").lower()
    named = next((f for f in FAMILIES if model.startswith(f)), None)  # "gemini-..." is never Claude
    return named or next((f for f, rx in _NAMES if rx.search(model)), None)


def _sources():
    return json.loads((ROOT / "guidance" / "sources.json").read_text("utf-8"))


def _stamp(text):
    return time.mktime(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))


def load(fam):
    """The newest valid copy: this person's own refresh, or the one shipped."""
    best = None
    for path in (ROOT / "guidance" / f"{fam}.json", store.home() / "guidance" / f"{fam}.json"):
        try:
            g = json.loads(path.read_text("utf-8"))
            sound = (len(g["rules"]) >= MIN_RULES and isinstance(g["digest"], str) and _stamp(g["captured"])
                     and all(isinstance(r["rule"], str) and len(r["rule"]) <= 300
                             and isinstance(r["applies_to"], str) for r in g["rules"]))
            if sound and (best is None or _stamp(g["captured"]) >= _stamp(best["captured"])):
                best = g
        except (OSError, ValueError, KeyError, TypeError):
            continue  # a damaged copy never replaces a sound one
    return best


def text_for(model):
    """Guidance for one target: its family's shared rules plus its own line's."""
    fam = family(model)
    g = load(fam) if fam else None
    if not g:
        return ""
    line = _LINES.search(model)
    line = line.group(0).lower() if line else None
    own = [r for r in g["rules"] if r["applies_to"] == line]
    shared = [r for r in g["rules"] if r["applies_to"] == "all"]
    out, size = [], 0
    for r in own + shared:
        out.append(f"- {r['rule']}")
        size += len(out[-1])
        if size > MAX_CHARS:
            break
    return f"=== PROMPTING GUIDANCE: {model} (official docs, {g['captured'][:10]}) ===\n" + "\n".join(out)


class _StayOfficial(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _require_official(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _require_official(url, hosts):
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname not in hosts:
        raise ValueError(f"not an official source: {url}")


def _fetch(url, hosts):
    _require_official(url, hosts)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.build_opener(_StayOfficial(hosts)).open(req, timeout=25) as r:
        if "html" in r.headers.get("Content-Type", ""):
            raise ValueError(f"expected markdown: {url}")
        return r.read(2_000_000).decode("utf-8", "replace")


def _version(text):
    return tuple(int(n) for n in re.findall(r"\d+", text))


def _pages(src):
    index = _fetch(src["index"], src["hosts"])
    lines = {}
    for m in re.finditer(src["discover"], index):
        lines.setdefault(m["line"], set()).add((_version(m["version"]), m.group(0)))
    urls = list(src["pages"])
    for found in lines.values():
        urls += [u for _, u in sorted(found, reverse=True)[:src["keep"]]]
    pages = {}
    for url in dict.fromkeys(urls):
        text = _fetch(url, src["hosts"])[:MAX_PAGE]
        if text not in pages.values():  # "latest" is often a copy of a versioned page
            pages[url] = text
    return pages


def _plain(text):
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`>#\\]+", "", text)
    return re.sub(r"\s+", " ", text).replace("’", "'").replace("“", '"').replace("”", '"').lower()


def verified(rules, pages):
    """Keep only rules whose supporting quote really is on the page they cite."""
    plain = {u: _plain(t) for u, t in pages.items()}
    keep, seen = [], set()
    for r in rules:
        quote = _plain(r["source_quote"]).strip()
        rule = " ".join(r["rule"].split())
        if len(quote) >= 30 and quote in plain.get(r["source_url"], "") and 15 <= len(rule) <= 300 and rule not in seen:
            seen.add(rule)
            keep.append({**r, "rule": rule, "applies_to": r["applies_to"].strip().lower() or "all"})
    return keep


def _state():
    try:
        state = json.loads((store.home() / "guidance" / "state.json").read_text("utf-8"))
        return {f: state[f] for f in FAMILIES if isinstance(state.get(f), dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")
    os.replace(tmp, path)


def refresh(fam, force=False, engine=None):
    """Bring one family up to date. Returns a one-line result; raises on failure."""
    src, now = _sources()[fam], time.strftime("%Y-%m-%dT%H:%M:%S%z")
    pages = _pages(src)
    digest = hashlib.sha256("\0".join(f"{u}\0{' '.join(t.split())}" for u, t in sorted(pages.items()))
                            .encode()).hexdigest()
    current = load(fam)
    if current and current["digest"] == digest and not force:
        return "unchanged"
    options, out = [engine] if engine else engines.candidates(None, store.config()), None
    if not options:
        raise engines.EngineError("no forge engine is installed")
    for engine in options:
        try:
            out = engines.run(engine, (ROOT / "instructions" / "distill.txt").read_text("utf-8"),
                              {"family": fam, "pages": [{"url": u, "text": t} for u, t in pages.items()]},
                              _SCHEMA, 300)
            break
        except engines.EngineError:
            if engine == options[-1]:
                raise
    offered = (out or {}).get("rules") or []
    rules = verified(offered, pages)
    if len(rules) < MIN_RULES:
        raise engines.EngineError(f"only {len(rules)} of {len(offered)} new rules could be verified")
    _write(store.ensure_home() / "guidance" / f"{fam}.json", {
        "family": fam, "captured": now, "digest": digest, "engine": "/".join(engine),
        "sources": list(pages), "rules": rules})
    return f"updated: {len(rules)} rules from {len(pages)} pages ({len(offered) - len(rules)} unverified dropped)"


def last_result(fam):
    return _state().get(fam, {}).get("result")


def refresh_all(families=FAMILIES, force=False, engine=None, due_days=None):
    results = {}
    with store.locked(".guidance.lock", wait=0) as mine:
        if not mine:
            return {f: "another refresh is running" for f in families}
        if due_days is not None:  # decided under the lock, so two starters never both check
            families = due(due_days)
        for fam in families:
            state = _state()
            entry = state.setdefault(fam, {})
            entry["tried"] = time.time()
            try:
                results[fam] = entry["result"] = refresh(fam, force, engine)
                entry["checked"] = time.time()
            except Exception as e:  # keep the old guidance; say why
                results[fam] = entry["result"] = f"failed: {e}"
            _write(store.home() / "guidance" / "state.json", state)
    return results


def due(days, now=None):
    """Families to check: a week since the last success, and a day since any attempt."""
    now, state = now or time.time(), _state()

    def checked(fam):  # guidance that shipped yesterday counts as checked yesterday
        g = load(fam)
        return max(state.get(fam, {}).get("checked", 0), _stamp(g["captured"]) if g else 0)
    return [f for f in FAMILIES
            if now - checked(f) > days * 86400
            and now - state.get(f, {}).get("tried", 0) > 86400]


def refresh_in_background(days):
    """Start a detached check when one is due. Never delays or endangers the prompt."""
    try:
        if not days or not due(days):
            return
        _start_check()
    except Exception as e:
        store.append("error.log", {"error": f"could not start the guidance check: {e!r}"})


def _start_check():
    env = {**os.environ, "CYBERPROMPT_BUSY": "1"}
    subprocess.Popen([sys.executable, str(ROOT / "bin" / "cyberprompt"), "guidance", "refresh", "--due"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=env)
