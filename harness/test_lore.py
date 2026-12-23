"""Offline tests for WORDRUNNER.EXE: true to the event, never in the way, never sent to the model."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_forge import FR, PASS, Scratch, answer  # noqa: E402
from forge import core, gates, lore, store  # noqa: E402
import build_lore  # noqa: E402

BOOK = lore.canon()


def entry(kind="rewrite", warrant="requests_untangled", ts="2026-12-23T12:00:00-0500", **kw):
    return {"ts": ts, "mode": "human", "host": "claude", "target": "claude-opus-5-6", "disposition": kind,
            "warrant": warrant if kind == "rewrite" else None, "error": None, "ms": 3800, "original": "fais ça",
            "dropped": [], **kw}


def shown(log, skips=(), mode="on"):
    return lore.notice(log[-1], log, list(skips), mode).split("\n")


class Canon(unittest.TestCase):
    def test_every_event_has_lines_in_every_era(self):
        for era in {s["era"] for s in BOOK["levels"]}:
            for moment in gates.WARRANTS + ("pass_through", "brief"):
                self.assertGreaterEqual(len(BOOK["voice"][era][moment]), 2, (era, moment))
        for moment in ("rejected", "negation", "token", "failed", "slow"):
            self.assertGreaterEqual(len(BOOK["voice"]["any"][moment]), 2, moment)

    def test_lines_are_short_and_never_repeat(self):
        lines = [x for era in BOOK["voice"].values() for pool in era.values() for x in pool]
        self.assertEqual(len(lines), len(set(lines)))
        self.assertLessEqual(max(map(len, lines)), 90)
        self.assertFalse([x for x in lines if "\n" in x])

    def test_every_shard_can_be_found(self):
        tally = lore.Tally()
        day = lambda i: f"2026-12-{i + 1:02}T03:00:00-0500"
        for i in range(10):
            tally.add(entry(ts=day(i), original="ne touche pas " + "a" * 1500, ms=16000, warrant="referent_bound",
                            host=("claude", "codex", "agy")[i % 3],
                            dropped=[{"reason": "self_correction"}] * 3 + [{"reason": "transcription_error"}] * 2))
        for i in range(5):
            tally.add(entry("pass_through"))
        for kind in ("rejected", "failed"):
            tally.add(entry(kind))
        for target in ("opus", "gpt-6.2-sol", "gemini-4-neon"):
            tally.add(entry(mode="brief", target=target, host=None, warrant="shaped_for_target"))
        tally.skip({"reason": "skipit"})
        tally.skip({"reason": "tag:hc"})
        self.assertEqual(tally.shards(), list(range(1, len(BOOK["shards"]) + 1)))

    def test_generated_copies_are_current(self):
        self.assertEqual([str(p) for p, _ in build_lore.stale()], [], "run: python3 harness/build_lore.py")


class Notice(unittest.TestCase):
    def test_the_fact_comes_first(self):
        for row, want in ((entry(), "requests untangled · 3.8 s"), (entry("pass_through"), "sent as typed"),
                          (entry("rejected"), "rewrite blocked"), (entry("failed"), "no rewrite available")):
            for mode in ("on", "quiet"):
                self.assertTrue(shown([row], mode=mode)[0].startswith(f"{lore.MARK} {want} ▸ LVL 0"), want)
        self.assertEqual(len(shown([entry()], mode="quiet")), 1)

    def test_the_line_fits_the_event(self):
        for row, pool in ((entry(warrant="dictation_cleanup", dropped=[{"reason": "transcription_error"}]), "stranger/dictation_cleanup"),
                          (entry(warrant="dictation_cleanup"), "stranger/requests_untangled"),
                          (entry("rejected", error="a prohibition or negation in the original is missing"), "any/negation"),
                          (entry("rejected", error="content token dropped without accounting: x"), "any/token"),
                          (entry("rejected", error="optimized_prompt is empty"), "any/rejected"),
                          (entry("failed", error="timeout"), "any/failed"), (entry(ms=16000), "any/slow")):
            era, moment = pool.split("/")
            self.assertIn(shown([row])[1][len(lore.VOICE):], BOOK["voice"][era][moment])

    def test_no_line_repeats_until_all_were_heard(self):
        pool = BOOK["voice"]["stranger"]["requests_untangled"]
        heard = [shown([entry()] * n)[1] for n in range(1, len(pool) + 1)]
        self.assertEqual(len(set(heard)), len(pool))

    def test_clear_prompts_are_mostly_silent(self):
        spoke = [len(shown([entry("pass_through")] * n)) > 1 for n in range(10, 19)]
        self.assertEqual(sum(spoke), 3)

    def test_news_is_told_exactly_once(self):
        told = {}
        first = lore.notice(entry("pass_through"), [entry("pass_through")], [], "on", told)
        self.assertIn("SHARD 01 · Exit Code 0, and 1 more", first)
        self.assertNotIn("▸▸", lore.notice(entry(), [entry("pass_through"), entry()], [], "on", told))
        log = [entry()] * 50
        self.assertIn("▸▸ LVL 1 · Jacked-In", lore.notice(entry(), log, [], "on", told))
        self.assertNotIn("▸▸", lore.notice(entry(), log + [entry()], [], "on", told))
        self.assertIn("SHARD 09", lore.notice(entry(), log, [{"reason": "tag:hc"}], "on", told))

    def test_shards_need_the_thing_they_describe(self):
        tally = lore.Tally()
        for target in ("opus", "gpt-6.2-sol", "gemini-4-neon"):
            tally.add(entry("failed", mode="brief", target=target))
        for reason in ("launch-argument", "headless", "scheduled", "unverified"):
            tally.skip({"reason": reason})
        self.assertFalse({9, 12, 13} & set(tally.shards()))

    def test_odd_rows_are_harmless(self):
        shown([{}, {"x": 1}, 7, {"dropped": [None], "ms": None, "ts": None, "disposition": "rewrite"}, entry()], [{}, 3])

    def test_our_pasted_lines_are_cleaned_and_other_peoples_are_not(self):
        ours = lore.notice(entry(), [entry()], [], "on", {})
        self.assertEqual(len(ours.split("\n")), 3)
        self.assertEqual(core.clean(f"{ours}\nmy real words"), "my real words")
        self.assertEqual(core.clean("▹ a bullet of mine\nx"), "▹ a bullet of mine\nx")


class Live(Scratch):
    def test_lore_never_reaches_the_model(self):
        self.config("GUIDANCE_DAYS=0")
        out = self.hook(FR)
        self.assertIn(lore.MARK, out["systemMessage"])
        context = out["hookSpecificOutput"]["additionalContext"]
        for word in ("WORDRUNNER", "XP", "SHARD", "LVL", "▹"):
            self.assertNotIn(word, context)

    def test_broken_lore_costs_nothing(self):
        plugin = self.dir / "plugin"
        import shutil
        shutil.copytree(build_lore.PLUGIN, plugin)
        (plugin / "lore" / "canon.json").write_text("{")
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from forge import lore; "
                "print(lore.header({'disposition': 'pass_through'}, 'on'))")
        import subprocess
        out = subprocess.run([sys.executable, "-c", code, str(plugin)], capture_output=True, text=True,
                             env={"CYBERPROMPT_HOME": str(self.home)})
        self.assertEqual(out.stdout.strip(), "cyberprompt: sent as typed", out.stderr)

    def test_news_survives_quiet_and_agy(self):
        self.config("GUIDANCE_DAYS=0", "LORE=quiet")
        self.assertNotIn("SHARD", self.hook(FR)["systemMessage"])
        self.config("GUIDANCE_DAYS=0")
        self.assertNotIn("SHARD", json.dumps(self.hook(FR, "agy")), "agy never shows it, so it must not count as told")
        self.assertIn("SHARD 01", self.hook(FR)["systemMessage"])
        self.assertNotIn("SHARD", self.hook(FR)["systemMessage"])

    def test_damaged_memory_costs_nothing(self):
        self.config("GUIDANCE_DAYS=0")
        (self.home / "lore.json").write_text("{")
        out = self.hook(FR)
        self.assertIn("hookSpecificOutput", out)
        self.assertIn("SHARD 01", out["systemMessage"])
        self.assertNotIn("SHARD", self.hook(FR)["systemMessage"])

    def test_off_means_no_persona(self):
        for out in (answer(), PASS, "nonsense"):
            self.stub("claude", out)
            text = self.hook(FR)["systemMessage"]
            self.assertNotRegex(text, r"WORDRUNNER|XP|choom|preem|▹")
            self.assertTrue(text.startswith("cyberprompt: "))

    def test_case_file(self):
        self.assertIn("Shards 0/20", self.run_cli("lore").stdout)
        self.hook(FR)
        self.assertIn("◆ Exit Code 0", self.run_cli("lore").stdout)
        self.assertIn("pinned above its desk", self.run_cli("lore", "1").stdout)
        locked = self.run_cli("lore", "20").stdout
        self.assertIn("How to find it", locked)
        self.assertNotIn("Build me this", locked)
        self.assertNotIn("ACT 2", self.run_cli("lore", "story").stdout)
        self.assertIn("SHARD 20 · This", self.run_cli("lore", "all").stdout)
        self.assertEqual(self.run_cli("lore", "21").returncode, 2)


# test_forge's own cases run from its file.
del Scratch
