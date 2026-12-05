"""Score a run (docs/04). Judge results are cached in runs/<run>/judge.csv.

  python scripts/score.py --run pilot-v1 --gate        # Phase 3: scores + pilot gate decision
  python scripts/score.py --run grid-v1                # Phase 6: scores + judge
  python scripts/score.py --run grid-v1 --agreement    # after hand-labelling handcheck/grid-v1/handcheck.csv
  python scripts/score.py --run dryrun-grid-v1 --fake  # dry run: SYNTHETIC judge, no cost
"""
import _path  # noqa: F401

import argparse
import sys

from turfwar.config import load_models
from turfwar.scoring import handcheck_agreement, pilot_gate, score_run


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--rejudge", action="store_true", help="ignore cached judge.csv")
    ap.add_argument("--fake", action="store_true", help="SYNTHETIC judge (dry runs only)")
    ap.add_argument("--gate", action="store_true", help="write results/<run>/pilot_gate.md")
    ap.add_argument("--agreement", action="store_true", help="compare with handcheck/<run>/handcheck.csv")
    args = ap.parse_args()

    if args.agreement:
        res = handcheck_agreement(args.run)
        print(res)
        return 0

    models = load_models()
    llm = None
    if not args.no_judge and not args.gate:
        if args.fake:
            from turfwar.fake import PolicyLLM

            llm = PolicyLLM(models)
        else:
            from turfwar.config import api_key
            from turfwar.llm import LLM

            llm = LLM(models, api_key())
    d = models.get("defaults", {})
    score_run(args.run, llm=llm, judge_model=models.get("judge_for") or models.get("judge_model", "gpt4omini"),
              judge_max_tokens=d.get("judge_max_tokens", 150), rejudge=args.rejudge)
    if args.gate:
        print(pilot_gate(args.run))
        print(f"written to results/{args.run}/pilot_gate.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
