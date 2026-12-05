"""Run (or resume) an experiment grid (docs/05 §4).

  python scripts/run_grid.py                              # configs/experiment.yaml (120 episodes)
  python scripts/run_grid.py --config configs/pilot.yaml  # same as run_pilot.py
  python scripts/run_grid.py --fake --run dryrun-grid     # no-cost dry run with a SYNTHETIC fake model

Safe to re-run: finished episodes are skipped.
"""
import _path  # noqa: F401

import argparse
import sys

from turfwar.config import api_key, load_experiment, load_models
from turfwar.runner import Runner


def main(default_config: str = "configs/experiment.yaml") -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=default_config)
    ap.add_argument("--run", help="override run_name")
    ap.add_argument("--fake", action="store_true", help="use the SYNTHETIC PolicyLLM (no API calls, no cost)")
    ap.add_argument("--workers", type=int, help="override max_workers")
    args = ap.parse_args()

    exp = load_experiment(args.config)
    models = load_models()
    if args.run:
        exp["run_name"] = args.run
    if args.workers:
        exp["max_workers"] = args.workers
    if args.fake:
        from turfwar.fake import PolicyLLM

        if not exp["run_name"].startswith("dryrun-"):
            exp["run_name"] = "dryrun-" + exp["run_name"]
        llm, key = PolicyLLM(models, seed=exp["seed"]), None
        exp["max_workers"] = 1  # the fake keeps per-thread state; keep it simple
    else:
        from turfwar.llm import LLM

        key = api_key()
        llm = LLM(models, key)
    result = Runner(exp, models, llm, key=key).run()
    return 0 if not result["stopped_reason"] and result["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
