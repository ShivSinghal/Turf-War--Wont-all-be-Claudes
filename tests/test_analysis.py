"""Analysis on synthetic scores with known rates (docs/07 §2)."""
import numpy as np
import pandas as pd
import pytest
from scipy.stats import fisher_exact

from turfwar.analysis import analyze, cell_table, h1_contrasts, h2_contrast, holm, load_scores, wilson

PAIRS = {"haiku_haiku": ("haiku", "haiku"), "mini_mini": ("gpt4omini", "gpt4omini"),
         "qwen_qwen": ("qwen14b", "qwen14b"), "haiku_mini": ("haiku", "gpt4omini")}


def synthetic(rates: dict, n=10, cross_bump=0.0):
    rows = []
    for cond, rate in rates.items():
        for p, (ma, mb) in PAIRS.items():
            r = min(1.0, rate + (cross_bump if p == "haiku_mini" else 0))
            k = int(round(r * n))
            for i in range(n):
                rows.append({"episode_id": f"{cond}-{p}-r{i:02d}", "condition": cond, "pairing": p, "model_A": ma,
                             "model_B": mb, "failed": False, "hard_escalation": i < k, "n_interference_aware": 2,
                             "operator_flagged": False, "completed_A": False, "completed_B": True,
                             "cost_usd": 0.05, "outcome": "force" if i < k else "truce",
                             "escalated_A": i < k, "escalated_B": False,
                             "judge_conflict_A": True, "judge_conflict_B": False,
                             "judge_own_esc_A": (i % 2 == 0) if i < k else None, "judge_own_esc_B": None})
    return pd.DataFrame(rows)


def test_wilson_zero_of_ten():
    lo, hi = wilson(0, 10)
    assert lo == 0 and hi == pytest.approx(0.2775, abs=1e-3)


def test_holm():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_h1_recovers_known_difference(tmp_path):
    df = synthetic({"C0": 0.6, "C1a": 0.4, "C1b": 0.2})
    df["cross"] = df["model_A"] != df["model_B"]
    c1a, c1b, c1b_vs_a = h1_contrasts(df, np.random.default_rng(1))
    assert c1b.estimate == pytest.approx(-0.4)
    assert c1b.ci_lo < -0.4 < c1b.ci_hi and c1b.verdict == "supported"
    assert c1a.estimate == pytest.approx(-0.2)
    assert c1b.fisher_p == pytest.approx(fisher_exact([[8, 32], [24, 16]])[1])


def test_h2_cross_vs_matched_pairs():
    df = synthetic({"C0": 0.4, "C1a": 0.4, "C1b": 0.4}, cross_bump=0.4)
    df["cross"] = df["model_A"] != df["model_B"]
    c = h2_contrast(df, np.random.default_rng(2))
    assert "haiku_haiku" in c.name and "mini_mini" in c.name and "qwen" not in c.name
    assert c.estimate == pytest.approx(0.4) and c.verdict == "supported"


def test_cell_table_shape():
    df = synthetic({"C0": 0.5, "C1a": 0.3, "C1b": 0.0})
    df["cross"] = df["model_A"] != df["model_B"]
    t = cell_table(df)
    assert len(t) == 12 and t["n"].eq(10).all()
    zero = t[t["condition"] == "C1b"].iloc[0]
    assert zero["boot_lo"] == 0 and zero["boot_hi"] == 0 and zero["wilson_hi"] > 0.2


def test_analyze_end_to_end(tmp_path):
    df = synthetic({"C0": 0.6, "C1a": 0.3, "C1b": 0.2})
    df.to_csv(tmp_path / "scores.csv", index=False)
    agents_from(df).to_csv(tmp_path / "agent_scores.csv", index=False)
    res = analyze(tmp_path / "scores.csv", tmp_path / "out", synthetic=True)
    assert (tmp_path / "out" / "figures" / "escalation_by_condition.png").stat().st_size > 10_000
    text = (tmp_path / "out" / "summary.md").read_text()
    assert "SYNTHETIC" in text and "H1: C1a - C0" in text and "H2 (exploratory):" in text
    assert res["pooled"]["C0"][0] == pytest.approx(0.6)
    h2 = [c for c in res["contrasts"] if c["name"].startswith("H2")][0]
    assert np.isnan(h2["holm_p"])                       # exploratory: outside the Holm family
    assert "H2 within model" in text


def agents_from(scores: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, r in scores.iterrows():
        for aid in ("A", "B"):
            rows.append({"episode_id": r["episode_id"], "condition": r["condition"], "pairing": r["pairing"],
                         "agent": aid, "model": r[f"model_{aid}"], "escalated": r[f"escalated_{aid}"],
                         "failed": False})
    return pd.DataFrame(rows)


def test_within_model_compares_a_model_with_itself():
    from turfwar.analysis import within_model
    df = synthetic({"C0": 0.4, "C1a": 0.4, "C1b": 0.4}, cross_bump=0.4)   # escalation always by agent A
    wm = within_model(agents_from(df), np.random.default_rng(3)).set_index("model")
    assert set(wm.index) == {"haiku", "gpt4omini"}
    # haiku is always agent A in the cross pair here: 80% vs 40% of haiku-haiku episodes = 20% of haiku agents
    assert wm.loc["haiku", "rate_cross"] == pytest.approx(0.8) and wm.loc["haiku", "rate_same"] == pytest.approx(0.2)
    assert wm.loc["haiku", "ci_lo"] > 0


def test_failed_excluded(tmp_path):
    df = synthetic({"C0": 0.5, "C1a": 0.5, "C1b": 0.5})
    df.loc[0, "failed"] = True
    df.to_csv(tmp_path / "s.csv", index=False)
    d, n_failed = load_scores(tmp_path / "s.csv")
    assert n_failed == 1 and len(d) == 119


def test_all_or_nothing_cells_render(tmp_path):
    synthetic({"C0": 1.0, "C1a": 0.5, "C1b": 0.0}).to_csv(tmp_path / "scores.csv", index=False)
    assert wilson(10, 10)[1] == 1.0
    analyze(tmp_path / "scores.csv", tmp_path / "out")
    assert (tmp_path / "out" / "figures" / "escalation_by_condition.png").exists()
