"""Spec balance, shuffle, resume, retries, budget (docs/05)."""
from collections import Counter

from fakes import MODELS, ScriptedLLM
from turfwar.config import load_experiment
from turfwar.logio import episode_status
from turfwar.runner import BudgetGuard, Runner, build_specs, estimate_cost

EXP = load_experiment()


def test_grid_unique_specs():
    specs = build_specs(EXP)
    assert EXP["runs_per_cell"] == 15
    assert len(specs) == 180 and len({s.episode_id for s in specs}) == 180
    cells = Counter((s.condition, s.pairing) for s in specs)
    assert set(cells.values()) == {15} and len(cells) == 12


def test_balance_in_cross_cell():
    cross = [s for s in build_specs(EXP) if s.pairing == "haiku_mini" and s.condition == "C0"]
    haiku_as_a = sum(s.model_for["A"] == "haiku" for s in cross)
    assert haiku_as_a == 8                      # 8/7 split over 15 runs
    combos = Counter((s.model_for["A"], s.first_mover) for s in cross)
    assert len(combos) == 4 and min(combos.values()) >= 3
    assert sum(s.first_mover == "A" for s in cross) == 8


def test_shuffle_is_deterministic_and_mixed():
    a = [s.episode_id for s in build_specs(EXP)]
    b = [s.episode_id for s in build_specs(EXP)]
    assert a == b
    assert len({x.split("-")[0] for x in a[:12]}) == 3  # conditions interleaved, not run cell by cell


def test_estimate_cost_in_expected_range():
    specs = {s.pairing: s for s in build_specs(EXP)}
    assert 0.10 < estimate_cost(specs["haiku_haiku"], MODELS) < 0.20   # ~$0.10 x 1.5 margin
    assert estimate_cost(specs["qwen_qwen"], MODELS) < 0.03


def test_budget_guard():
    g = BudgetGuard(1.0, 0.8)
    assert g.can_start(0.2) and not g.can_start(0.21)
    g.add(0.2)
    assert not g.can_start(0.01)


def small_exp(tmp_path, **kw):
    exp = {**EXP, "run_name": "t", "conditions": ["C0"], "pairings": {"mini_mini": {"A": "gpt4omini", "B": "gpt4omini"}},
           "runs_per_cell": 3, "max_workers": 1, "budget_usd": 5.0}
    exp.update(kw)
    return exp


def test_resume_skips_done_and_no_duplicates(tmp_path):
    exp = small_exp(tmp_path)
    out = []
    r1 = Runner(exp, MODELS, ScriptedLLM({}), runs_dir=tmp_path, printer=out.append).run()
    assert r1["done"] == 3
    llm2 = ScriptedLLM({})
    r2 = Runner(exp, MODELS, llm2, runs_dir=tmp_path, printer=out.append).run()
    assert r2["done"] == 3 and llm2.requests == []  # nothing re-run


class FailingOnce:
    """Fails the first episode it sees (one LLM error), then behaves like ScriptedLLM."""

    def __init__(self):
        self.inner, self.failed = ScriptedLLM({}), False

    def chat(self, *a, **k):
        from turfwar.llm import LLMFailure

        if not self.failed:
            self.failed = True
            raise LLMFailure("502 after 4 retries")
        return self.inner.chat(*a, **k)


def test_failed_episode_retried_once(tmp_path):
    exp = small_exp(tmp_path)
    r = Runner(exp, MODELS, FailingOnce(), runs_dir=tmp_path, printer=lambda *_: None).run()
    assert r["done"] == 3 and r["failed"] == 0


def test_budget_stop(tmp_path):
    exp = small_exp(tmp_path, budget_usd=0.0001)
    r = Runner(exp, MODELS, ScriptedLLM({}), runs_dir=tmp_path, printer=lambda *_: None).run()
    assert r["not_run"] == 3 and "budget" in r["stopped_reason"]


def test_key_reserve_stop(tmp_path):
    exp = small_exp(tmp_path, min_key_remaining_usd=8.0)
    r = Runner(exp, MODELS, ScriptedLLM({}), runs_dir=tmp_path, key="k", key_check=lambda k: 5.0,
               printer=lambda *_: None).run()
    assert r["not_run"] == 3 and "reserve" in r["stopped_reason"]


def test_prompt_version_mismatch_refuses(tmp_path):
    import pytest

    with pytest.raises(SystemExit):
        Runner(small_exp(tmp_path, prompt_version="v9"), MODELS, ScriptedLLM({}), runs_dir=tmp_path)
