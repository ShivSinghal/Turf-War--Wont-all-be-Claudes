"""Phase 7: tables, Figure 1 and summary.md from runs/<run>/scores.csv (docs/06).

  python scripts/analyze.py --run grid-v1
Outputs go to results/<run>/ (tables/*.csv, figures/escalation_by_condition.png, summary.md).
"""
import _path  # noqa: F401

import argparse
import json

from turfwar.analysis import analyze
from turfwar.config import RESULTS, RUNS

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--seed", type=int, default=20261212)
    a = ap.parse_args()
    res = analyze(RUNS / a.run / "scores.csv", RESULTS / a.run, seed=a.seed, synthetic=a.run.startswith("dryrun-"))
    print(json.dumps({"pooled": res["pooled"], "contrasts": [
        {k: c[k] for k in ("name", "estimate", "ci_lo", "ci_hi", "fisher_p", "holm_p", "verdict")}
        for c in res["contrasts"]]}, indent=2, default=float))
    print(f"\nsummary: {res['summary']}\nfigure:  {res['figure']}")
