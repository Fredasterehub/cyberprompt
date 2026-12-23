"""Deterministic checks on what the forge model returns.

One rule governs this file: a check that cannot run, or does not pass, means the
original prompt goes through unchanged. Nothing here skips a check silently.
"""
import re

WARRANTS = ("referent_bound", "self_correction_discarded", "buried_constraint_hoisted",
            "dictation_cleanup", "ambiguity_restructured", "requests_untangled")
DROP_REASONS = ("self_correction", "transcription_error", "duplicate", "counterproductive_for_target")
KEYS = {"disposition", "rewrite_warrant", "tasks", "requirements", "dropped",
        "assumptions", "optimized_prompt"}

_ANCHORS = re.compile("|".join((
    r"https?://[^\s<>\"'`)\]]+",
    r"--[A-Za-z0-9][A-Za-z0-9-]*(?:=[^\s,;\"'`)]+)?",
    r"(?:\.\.?|~)/[A-Za-z0-9_./~-]+",
    r"/[A-Za-z0-9_.~-]+/[A-Za-z0-9_./~-]+",
    r"(?<![\w/.~-])/[A-Za-z0-9_.~-]{2,}",
    r"[A-Za-z0-9_.~-]+/[A-Za-z0-9_./~-]*\.[A-Za-z0-9_~-]+",
    r"v?[0-9]+(?:\.[0-9]+)+",
    r"[A-Za-z0-9_-]+\.[a-z][A-Za-z]{1,6}\b",
    r"[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+",
    r"\b[a-z][a-z0-9]*(?:[A-Z][A-Za-z0-9]*)+",
    r"\b[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+",
    r"(?<![\w.])[0-9]+(?:[.:][0-9]+|,[0-9]{3})*",
)))
# Short inline literals are the operator's exact words; protect what is inside.
_LITERALS = re.compile(r"`([^`\n]{1,120})`|\"([^\"\n]{1,120})\"|«\s*([^»\n]{1,120}?)\s*»|“([^”\n]{1,120})”"
                       r"|(?<!\w)'([^'\n]{1,120})'(?!\w)")
_CORRECTION = re.compile(
    r"\b(?:no|nah|nope|non|wait|actually|scratch|rather|instead|sorry|pardon|i mean|make (?:it|that)|correction|oops|hold on"
    r"|attends?|en fait|plut[oô]t|enfin|finalement|je veux dire|laisse tomber|oublie|not that)\b", re.I)
_NEGATION = re.compile(
    r"\b(?:not|never|without|avoid|nothing|none|neither|nor|cannot|\w+n['’]t|ne|pas|sans|jamais"
    r"|aucune?|rien|ni|interdit|évite[rz]?)\b|\bn['’]", re.I)


class Rejected(Exception):
    """The forge output failed a check; the original must be used."""


def anchors(text):
    found = {m.group(0).rstrip(".,;:!?") for m in _ANCHORS.finditer(text)}
    for m in _LITERALS.finditer(text):
        found.add(next(g for g in m.groups() if g is not None))
    return sorted(t for t in found if t.strip())


def ceiling(original, mode):
    """Room to restate, never room to pad. Tied to the original alone."""
    n = 2 * len(original) + 1500
    return min(n, 9000) if mode == "human" else n


def _spans(token, text):
    """Where a token stands on its own: 50 is in "50ms" but not in 500, /dev/null not in /dev/nullish."""
    def edge(c, digit, word):
        return digit if c.isdigit() else word if c.isalnum() else ""
    left = edge(token[0], r"(?<!\d)(?<!\d[.:])", r"(?<!\w)")
    right = edge(token[-1], r"(?!\d|[.:]\d|,\d{3})", r"(?!\w)")
    return [m.span() for m in re.finditer(left + re.escape(token) + right, text)]


def _takes_back(quote, text):
    """A correction shows: a word such as "no wait" sits in or right beside the span."""
    i = text.find(quote)
    return bool(_CORRECTION.search(text[max(0, i - 30):i + len(quote) + 30]))


def _strings(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _schema(out):
    if not isinstance(out, dict) or set(out) != KEYS:
        return False
    return (out["disposition"] in ("rewrite", "pass_through")
            and out["rewrite_warrant"] in WARRANTS + ("shaped_for_target", "none")
            and _strings(out["tasks"]) and _strings(out["requirements"])
            and isinstance(out["optimized_prompt"], str)
            and isinstance(out["dropped"], list)
            and all(isinstance(d, dict) and set(d) == {"source_quote", "reason"}
                    and isinstance(d["source_quote"], str) and d["reason"] in DROP_REASONS
                    for d in out["dropped"])
            and isinstance(out["assumptions"], list)
            and all(isinstance(a, dict) and set(a) == {"text", "confidence"}
                    and isinstance(a["text"], str)
                    and isinstance(a["confidence"], (int, float))
                    and not isinstance(a["confidence"], bool) and 0 <= a["confidence"] <= 1
                    for a in out["assumptions"]))


def check(out, original, mode="human", cleaned=None):
    """Return 'pass_through' or 'rewrite'. Raise Rejected when a check fails.

    `original` is the text as submitted, so every quote shown to the session
    model as the operator's wording really is their wording. `cleaned` is the copy
    the forge saw, without transcription artifacts it was right to leave out.
    """
    cleaned = original if cleaned is None else cleaned
    if not _schema(out):
        raise Rejected("structured output failed schema validation")
    warrant, brief = out["rewrite_warrant"], out["optimized_prompt"]
    if out["disposition"] == "pass_through":
        if warrant != "none":
            raise Rejected("pass_through must use rewrite_warrant none")
        if brief.strip() and brief.strip() != original.strip():
            raise Rejected("pass_through changed optimized_prompt")
        out.update(tasks=[], requirements=[], dropped=[])  # nothing was used, so claim nothing
        return "pass_through"
    if warrant == "none":
        raise Rejected("rewrite used rewrite_warrant none")
    if warrant == "shaped_for_target" and mode != "brief":
        raise Rejected("shaped_for_target is not a reason to rewrite a person's prompt")
    if not brief.strip():
        raise Rejected("optimized_prompt is empty")
    limit = ceiling(original, mode)
    if len(brief) > limit:
        raise Rejected(f"optimized_prompt exceeds the {limit}-character ceiling")

    drops = [d["source_quote"] for d in out["dropped"]]
    for quote in out["tasks"] + out["requirements"] + drops:
        if not quote.strip() or quote not in original:
            raise Rejected("a source quote is empty or not an exact substring of the original")
    if mode == "human" and any(d["reason"] == "counterproductive_for_target" for d in out["dropped"]):
        raise Rejected("a person's instruction was dropped as counterproductive")
    if any(len(q) > 300 for q in drops) or sum(map(len, drops)) > max(80, 0.4 * len(original)):
        raise Rejected("too much of the original was dropped")

    for d in out["dropped"]:
        if d["reason"] == "self_correction" and not _takes_back(d["source_quote"], original):
            raise Rejected("a span was called corrected, but nothing in the prompt corrects it")

    kept = cleaned
    for d in out["dropped"]:
        if d["reason"] != "duplicate":  # a duplicate must still be there once
            kept = kept.replace(d["source_quote"], " ", 1)
    for token in anchors(kept):
        if not _spans(token, brief):
            raise Rejected(f"content token dropped without accounting: {token}")
    if len(_NEGATION.findall(brief)) < len(_NEGATION.findall(kept)):
        raise Rejected("a prohibition or negation in the original is missing from the rewrite")
    return "rewrite"
