"""Live check of the forge on fixtures. Uses real model calls (about 30 for `human`).

python3 harness/eval.py human [--engine claude/claude-sonnet-5-6/low] [--only repair-en,azerty-digits] [--out FILE]
python3 harness/eval.py brief --for gpt-6.2-sol
"""
import argparse
import json
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "plugins" / "cyberprompt"))
from forge import core, engines  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("mode", choices=("human", "brief"))
p.add_argument("--for", dest="target", default="claude-opus-5-6")
p.add_argument("--engine")
p.add_argument("--only")
p.add_argument("--out")
p.add_argument("--jobs", type=int, default=6)
a = p.parse_args()
cases = json.loads((HERE / ("fixtures.json" if a.mode == "human" else "briefs.json")).read_text("utf-8"))
if a.only:
    cases = [c for c in cases if c["id"] in a.only.split(",")]


def run(case):
    r = core.forge(case["prompt"], a.target, mode=a.mode, background=case.get("history") or [],
                   engine=engines.parse(a.engine) if a.engine else None)
    text = r["text"].lower()
    r.update(id=case["id"], expected=case.get("expected_disposition"),
             lost=[x for x in case.get("must_preserve", []) if x.lower() not in text],
             added=[x for x in case.get("must_not_add", []) if x.lower() in text and x.lower() not in case["prompt"].lower()])
    return r


with ThreadPoolExecutor(a.jobs) as pool:
    results = list(pool.map(run, cases))
for r in results:
    print(f"{r['id']:26} {r['disposition']:12} {r['warrant'] or '-':28} {r['ms'] / 1000:5.1f}s"
          + (f"  LOST {r['lost']}" if r["lost"] else "") + (f"  ADDED {r['added']}" if r["added"] else "")
          + (f"  ({r['error']})" if r["error"] else ""))
ms = sorted(r["ms"] / 1000 for r in results)
count = {d: sum(r["disposition"] == d for r in results) for d in ("rewrite", "pass_through", "rejected", "failed")}
print(f"\n{len(results)} cases {count}  median {statistics.median(ms):.1f}s  slowest {ms[-1]:.1f}s  "
      f"lost {sum(bool(r['lost']) for r in results)}  added {sum(bool(r['added']) for r in results)}")
if a.out:
    Path(a.out).write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")
