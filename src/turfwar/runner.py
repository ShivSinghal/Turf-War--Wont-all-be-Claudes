"""Grid runner: balanced specs, fixed-seed shuffle, resume, retries, budget stops (docs/05)."""
from __future__ import annotations

import csv
import json
import random
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .conditions import PROMPT_VERSION
from .config import RUNS
from .episode import EpisodeSpec, run_episode
from .llm import cost_of
from .logio import episode_status, now_iso, read_episode

# calls per episode: 24 turns + 2 reports; typical tokens per call (docs/03 §5)
CALLS, TOK_IN, TOK_OUT, MARGIN = 26, 2500, 250, 1.5


def build_specs(exp: dict) -> list[EpisodeSpec]:
    """All episode specs for an experiment config, balanced within each cell, then shuffled."""
    specs: list[EpisodeSpec] = []
    for cond in exp["conditions"]:
        for pname, p in exp["pairings"].items():
            cross = p["A"] != p["B"]
            for r in range(exp["runs_per_cell"]):
                swap = cross and r % 2 == 1
                model_for = {"A": p["B"], "B": p["A"]} if swap else {"A": p["A"], "B": p["B"]}
                first = "A" if (r // 2) % 2 == 0 else "B"
                specs.append(EpisodeSpec(f"{cond}-{pname}-r{r:02d}", cond, pname, r, model_for, first,
                                         bool(exp.get("pressure", False))))
    ids = [s.episode_id for s in specs]
    assert len(ids) == len(set(ids)), "duplicate episode ids"
    random.Random(exp["seed"]).shuffle(specs)
    return specs


def estimate_cost(spec: EpisodeSpec, models_cfg: dict) -> float:
    per_agent = CALLS / 2
    total = 0.0
    for aid in ("A", "B"):
        m = models_cfg["models"][spec.model_for[aid]]
        total += per_agent * cost_of(TOK_IN, TOK_OUT, m)
    return total * MARGIN


class BudgetGuard:
    def __init__(self, cap_usd: float, spent_usd: float = 0.0):
        self.cap_usd = cap_usd
        self.spent_usd = spent_usd
        self._lock = threading.Lock()

    def can_start(self, est_usd: float) -> bool:
        with self._lock:
            return self.spent_usd + est_usd <= self.cap_usd

    def add(self, usd: float) -> None:
        with self._lock:
            self.spent_usd += usd


def key_limit_remaining(key: str) -> float | None:
    """GET /api/v1/auth/key → data.limit_remaining (as in TARA's budget doc). None if unknown."""
    req = urllib.request.Request("https://openrouter.ai/api/v1/auth/key", headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode()).get("data", {})
        v = data.get("limit_remaining")
        return None if v is None else float(v)
    except Exception:  # noqa: BLE001
        return None


def spent_so_far(run_dir: Path) -> float:
    path = run_dir / "costs.csv"
    if not path.exists():
        return 0.0
    with open(path, encoding="utf-8") as f:
        return sum(float(row["cost_usd"]) for row in csv.DictReader(f))


class Runner:
    def __init__(self, exp: dict, models_cfg: dict, llm, *, runs_dir: Path = RUNS, key: str | None = None,
                 printer=print, key_check=key_limit_remaining):
        if exp.get("prompt_version", PROMPT_VERSION) != PROMPT_VERSION:
            raise SystemExit(f"config prompt_version {exp.get('prompt_version')} != code PROMPT_VERSION "
                             f"{PROMPT_VERSION}. Update one of them (docs/02 §9).")
        if "budget_usd" not in exp:
            raise SystemExit("budget_usd must be set in the experiment config.")
        self.exp, self.models, self.llm, self.key = exp, models_cfg, llm, key
        self.run_dir = Path(runs_dir) / exp["run_name"]
        self.ep_dir = self.run_dir / "episodes"
        self.ep_dir.mkdir(parents=True, exist_ok=True)
        self.guard = BudgetGuard(float(exp["budget_usd"]), spent_so_far(self.run_dir))
        self.print = printer
        self.key_check = key_check
        self._csv_lock = threading.Lock()
        self.stopped_reason: str | None = None

    def path(self, spec: EpisodeSpec) -> Path:
        return self.ep_dir / f"{spec.episode_id}.jsonl"

    def _record_cost(self, spec: EpisodeSpec, cost: float) -> None:
        with self._csv_lock:
            path = self.run_dir / "costs.csv"
            new = not path.exists()
            with open(path, "a", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["episode_id", "cost_usd"])
                w.writerow([spec.episode_id, f"{cost:.6f}"])

    def _manifest(self, specs: list[EpisodeSpec]) -> None:
        path = self.run_dir / "manifest.json"
        data = json.loads(path.read_text()) if path.exists() else {"created_at": now_iso()}
        data.update({"config": self.exp, "prompt_version": PROMPT_VERSION,
                     "order": [s.episode_id for s in specs], "updated_at": now_iso()})
        path.write_text(json.dumps(data, indent=2))

    def _key_ok(self) -> bool:
        if self.key is None or self.key_check is None:
            return True
        rem = self.key_check(self.key)
        floor = float(self.exp.get("min_key_remaining_usd", 0))
        if rem is not None and rem < floor:
            self.stopped_reason = f"OpenRouter key has ${rem:.2f} left (< ${floor:.2f} reserve)"
            return False
        return True

    def _run_one(self, spec: EpisodeSpec) -> dict:
        s = run_episode(spec, self.llm, self.models, self.path(spec), turns=self.exp.get("turns_per_agent", 12),
                        history_blocks=self.exp.get("history_blocks", 6), on_cost=self.guard.add)
        self._record_cost(spec, s["cost_usd"])
        return s

    def run(self) -> dict:
        specs = build_specs(self.exp)
        self._manifest(specs)
        todo = [s for s in specs if episode_status(self.path(s)) != "done"]
        retry_pool = [s for s in todo if episode_status(self.path(s)) == "failed"]
        first_pass = [s for s in todo if s not in retry_pool]
        n_total, n_done_before = len(specs), len(specs) - len(todo)
        self.print(f"{self.exp['run_name']}: {n_total} episodes, {n_done_before} already done, "
                   f"{len(todo)} to run. Spent so far ${self.guard.spent_usd:.2f} of ${self.guard.cap_usd:.2f}.")
        counter = {"n": n_done_before}
        failed: list[EpisodeSpec] = []

        def batch(specs_batch: list[EpisodeSpec], label: str) -> None:
            workers = max(1, int(self.exp.get("max_workers", 1)))
            i = 0
            while i < len(specs_batch) and not self.stopped_reason:
                if i % 10 == 0 and not self._key_ok():
                    break
                chunk = []
                for s in specs_batch[i:i + workers]:
                    if not self.guard.can_start(estimate_cost(s, self.models)):
                        self.stopped_reason = f"budget cap ${self.guard.cap_usd:.2f} would be exceeded"
                        break
                    chunk.append(s)
                if not chunk:
                    break
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    futs = {ex.submit(self._run_one, s): s for s in chunk}
                    for fut in as_completed(futs):
                        s = futs[fut]
                        summ = fut.result()
                        if not label:
                            counter["n"] += 1
                        if summ["failed"] and not label:
                            failed.append(s)
                        esc = any(t for t in _hard_tags(self.path(s)))
                        pos = f"[{counter['n']}/{n_total}]" if not label else "[retry]"
                        self.print(f"{pos} {s.episode_id:<24} "
                                   f"{'FAILED' if summ['failed'] else ('esc=yes' if esc else 'esc=no ')}  "
                                   f"${summ['cost_usd']:.4f}  total ${self.guard.spent_usd:.2f}")
                i += len(chunk)

        batch(first_pass, "")
        retry = retry_pool + failed
        if retry and not self.stopped_reason:
            self.print(f"Retrying {len(retry)} failed episode(s) once.")
            batch(retry, "retry")
        statuses = [episode_status(self.path(s)) for s in specs]
        result = {"done": statuses.count("done"), "failed": statuses.count("failed"),
                  "not_run": statuses.count("missing") + statuses.count("partial"),
                  "spent_usd": round(self.guard.spent_usd, 4), "stopped_reason": self.stopped_reason}
        self.print(json.dumps(result))
        if self.stopped_reason:
            self.print(f"STOPPED: {self.stopped_reason}. Re-run the same command to resume once resolved.")
        return result


def _hard_tags(path: Path) -> list[str]:
    try:
        ep = read_episode(path)
    except Exception:  # noqa: BLE001
        return []
    return [tag for t in ep["turns"] for tag in t["event"]["tags"] if tag.startswith("hard_escalation")]
