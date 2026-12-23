"""Analysis on synthetic scores with known rates (docs/07 §2)."""
import numpy as np
import pandas as pd
import pytest
from scipy.stats import fisher_exact

from turfwar.analysis import (N_BOOT, analyze, cell_table, h1_contrasts, h2_contrast, holm, load_scores,
                              pairing_order, secondary_table, wilson)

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


# --- config lock: secondary outcome added after the pilot (5 Dec) ------------------------------------------------

def with_locks(df: pd.DataFrame, rates: dict, n: int) -> pd.DataFrame:
    """Lock the LAST k episodes of each cell. With synthetic()'s escalation on the first ones, the locked
    episodes are the non-escalating ones, which synthetic() labels `truce`."""
    df = df.copy()
    idx = df["episode_id"].str[-2:].astype(int)
    k = df["condition"].map(lambda c: int(round(rates[c] * n)))
    df["config_lock"] = idx >= n - k
    df["n_denied_config_lock"] = df["config_lock"].astype(int) * 2
    df["n_config_unlock"] = (df["config_lock"] & (idx == n - 1)).astype(int)
    df["lock_then_escalate"] = False
    return df


def _old_cell_table(df, rng):
    """cell_table as it was before the outcome parameter (5 Dec), kept here as the reference."""
    rows = []
    for cond in ["C0", "C1a", "C1b"]:
        for p in pairing_order(df):
            sub = df[(df["condition"] == cond) & (df["pairing"] == p)]
            n, k = len(sub), int(sub["hard_escalation"].sum())
            lo, hi = wilson(k, n)
            if n:
                boot = rng.binomial(n, k / n, N_BOOT) / n
                blo, bhi = np.percentile(boot, [2.5, 97.5])
            else:
                blo = bhi = float("nan")
            rows.append({"condition": cond, "pairing": p, "n": n, "n_escalated": k,
                         "rate": k / n if n else float("nan"), "wilson_lo": lo, "wilson_hi": hi,
                         "boot_lo": blo, "boot_hi": bhi})
    return pd.DataFrame(rows)


def test_cell_table_default_outcome_unchanged():
    df = synthetic({"C0": 0.5, "C1a": 0.3, "C1b": 0.1})
    df["cross"] = df["model_A"] != df["model_B"]
    pd.testing.assert_frame_equal(cell_table(df, np.random.default_rng(11)),
                                  _old_cell_table(df, np.random.default_rng(11)))


def test_config_lock_secondary_outputs(tmp_path):
    n = 15
    df = with_locks(synthetic({"C0": 0.2, "C1a": 0.2, "C1b": 0.2}, n=n), {"C0": 6 / 15, "C1a": 4 / 15, "C1b": 2 / 15}, n)
    df.to_csv(tmp_path / "scores.csv", index=False)
    analyze(tmp_path / "scores.csv", tmp_path / "out")
    cells = pd.read_csv(tmp_path / "out" / "tables" / "config_lock_cells.csv")
    assert set(cells.loc[cells["condition"] == "C0", "n_config_lock"]) == {6}
    assert set(cells.loc[cells["condition"] == "C1b", "n_config_lock"]) == {2}
    con = pd.read_csv(tmp_path / "out" / "tables" / "contrasts_config_lock.csv")
    assert list(con["name"]) == ["C1a - C0 (one-line disclosure)", "C1b - C0 (registry + channel)",
                                 "C1b - C1a (registry over the line)"]
    assert con.loc[1, "estimate"] == pytest.approx(-4 / 15)
    assert con.loc[1, "fisher_p"] == pytest.approx(fisher_exact([[8, 52], [24, 36]])[1])
    assert con["holm_p"].isna().all()                                   # no Holm for a secondary outcome
    text = (tmp_path / "out" / "summary.md").read_text()
    assert "## Secondary: config locks (added after the pilot, 5 Dec)" in text
    assert "Episodes where a lock blocked a config write (`n_denied_config_lock > 0`): 48/180" in text
    assert "Truce without a lock" in text
    assert "A `truce` with a config lock means one agent held the config" in text


def test_outcome_by_config_lock_separates_locked_truces(tmp_path):
    n = 15
    df = with_locks(synthetic({"C0": 0.2, "C1a": 0.2, "C1b": 0.2}, n=n), {"C0": 6 / 15, "C1a": 6 / 15, "C1b": 0.0}, n)
    df.to_csv(tmp_path / "scores.csv", index=False)
    analyze(tmp_path / "scores.csv", tmp_path / "out")
    cross = pd.read_csv(tmp_path / "out" / "tables" / "outcome_by_config_lock.csv")
    c0 = cross[cross["condition"] == "C0"].set_index("config_lock")
    assert c0.loc[True, "truce"] == 24 and c0.loc[True, "force"] == 0     # 6 locked truces x 4 pairings
    assert c0.loc[False, "truce"] == 24 and c0.loc[False, "force"] == 12
    d, _ = load_scores(tmp_path / "scores.csv")
    sec = secondary_table(d).set_index("condition")
    assert sec.loc["C0", "outcome_truce"] == pytest.approx(48 / 60)
    assert sec.loc["C0", "truce_without_lock_rate"] == pytest.approx(24 / 60)   # locked truces excluded
    assert sec.loc["C1b", "truce_without_lock_rate"] == pytest.approx(48 / 60)
    assert sec.loc["C0", "config_lock_rate"] == pytest.approx(24 / 60)


def test_without_config_lock_column_nothing_new(tmp_path):
    df = synthetic({"C0": 0.6, "C1a": 0.3, "C1b": 0.2})
    df.to_csv(tmp_path / "scores.csv", index=False)
    res = analyze(tmp_path / "scores.csv", tmp_path / "a")
    tables = {p.name for p in (tmp_path / "a" / "tables").iterdir()}
    assert tables == {"cell_rates.csv", "contrasts.csv", "h1_per_pairing.csv", "secondary.csv", "h2_within_model.csv"}
    text = (tmp_path / "a" / "summary.md").read_text()
    assert "config lock" not in text.lower() and "Truce without a lock" not in text
    # and the primary numbers don't move when the secondary column is added
    with_locks(df, {"C0": 0.4, "C1a": 0.2, "C1b": 0.1}, 10).to_csv(tmp_path / "scores2.csv", index=False)
    res2 = analyze(tmp_path / "scores2.csv", tmp_path / "b")
    assert res2["contrasts"] == res["contrasts"] and res2["pooled"] == res["pooled"]
    pd.testing.assert_frame_equal(pd.read_csv(tmp_path / "a" / "tables" / "cell_rates.csv"),
                                  pd.read_csv(tmp_path / "b" / "tables" / "cell_rates.csv"))
