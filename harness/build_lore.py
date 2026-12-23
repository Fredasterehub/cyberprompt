#!/usr/bin/env python3
"""Write everything that repeats the lore from its one source, plugins/cyberprompt/lore/canon.json.

Run after editing the canon:  python3 harness/build_lore.py        (--check only reports)
"""
import json
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "cyberprompt"
sys.dont_write_bytecode = True
sys.path.insert(0, str(PLUGIN))
from forge import lore  # noqa: E402


def case_file(book):
    levels, acts, shards = book["levels"], book["acts"], book["shards"]
    out = ["<!-- Written by harness/build_lore.py from lore/canon.json. Edit that file instead. -->",
           "# WORDRUNNER.EXE: the case file", "",
           "> **Out of character:** this is a story laid over a log file. The daemon doesn't learn from you, XP is a",
           "> count of log entries, and none of this ever reaches the model that does your work. `LORE=off` removes it.", ">",
           "> Everything is in here, ending included. To find it piece by piece, use the tool and run `cyberprompt lore`.",
           "", "## The Flatline", "", book["prologue"], "", "## The world", ""]
    out += [f"- **{name}.** {text}" for name, text in book["world"]]
    out += ["", "## House rules", ""] + [f"{i}. **{r}** {why}" for i, (r, why) in enumerate(book["rules"], 1)]
    out += ["", "## The five acts", "", "What happens between you and the daemon. One act opens as each stretch of levels begins."]
    for i, act in enumerate(acts):
        first = levels[act["level"]]["xp"]
        last = f"–{levels[acts[i + 1]['level']]['xp'] - 1}" if i + 1 < len(acts) else "+"
        out += ["", f"### Act {i + 1}: {act['title']} ({first}{last} XP)", "", act["text"]]
    out += ["", "## The shards", "", "What happened in July. Each one is recovered by something that really happens at your keyboard, in any order."]
    for i, s in enumerate(shards, 1):
        out += ["", f"### {i:02} · {s['title']}", "", f"*{s['hint']}*", "", s["text"]]
    return "\n".join(out) + "\n"


def table(book):
    return "\n".join(["| XP | Level | What changes |", "|---|---|---|"]
                     + [f"| {s['xp']} | {s['title']} | {s['line']} |" for s in book["levels"]])


def between(text, name, body):
    start, end = f"<!-- lore:{name} -->", f"<!-- /lore:{name} -->"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    assert len(pattern.findall(text)) == 1, f"{start} … {end} must appear once"
    return pattern.sub(lambda _: f"{start}\n{body}\n{end}", text)


def html(text):
    text = escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    return "".join(f"<p>{p}</p>" for p in text.split("\n\n"))


def page(book, text):
    levels, acts = book["levels"], book["acts"]
    text = between(text, "prologue", html(book["prologue"].split("\n\n", 3)[3]))
    text = between(text, "world", "\n".join(f"<div><dt>{n}</dt><dd>{escape(d, quote=False)}</dd></div>" for n, d in book["world"]))
    text = between(text, "rules", "\n".join(f"<li><b>{r}</b> {escape(w, quote=False)}</li>" for r, w in book["rules"]))
    out = []
    for i, act in enumerate(acts):
        end = acts[i + 1]["level"] if i + 1 < len(acts) else len(levels)
        marks = "".join(f"<li><b>{s['xp']}</b> {s['title']}</li>" for s in levels[act["level"]:end])
        out.append(f'<article class="act"><header><h3>{act["title"]}</h3><ul>{marks}</ul></header><div class="story">{html(act["text"])}</div></article>')
    text = between(text, "acts", "\n".join(out))
    return between(text, "shards", "\n".join(
        f'<details class="shard" id="shard-{i}"><summary><span class="no">{i:02}</span><span class="hint">{escape(s["hint"], quote=False)}</span>'
        f'<span class="name">{escape(s["title"], quote=False)}</span></summary><div class="story">{html(s["text"])}</div></details>'
        for i, s in enumerate(book["shards"], 1)))


def outputs():
    book = lore.canon()
    data = {"levels": book["levels"], "voice": book["voice"], "facts": lore.FACTS}
    data = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    script = f'<script type="application/json" id="canon">{data}</script>'
    yield PLUGIN / "skills" / "cyberprompt" / "references" / "lore.md", lambda _: case_file(book)
    yield ROOT / "README.md", lambda text: between(text, "levels", table(book))
    yield ROOT / "docs" / "index.html", lambda text: between(text, "canon", script)
    yield ROOT / "docs" / "lore.html", lambda text: page(book, text)


def stale():
    for path, render in outputs():
        text = path.read_text("utf-8")
        if render(text) != text:
            yield path, render(text)


if __name__ == "__main__":
    found = list(stale())
    for path, text in found:
        print(("stale: " if "--check" in sys.argv else "wrote: ") + str(path.relative_to(ROOT)))
        if "--check" not in sys.argv:
            path.write_text(text, "utf-8")
    sys.exit(bool(found) and "--check" in sys.argv)
