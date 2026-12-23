# Build plan — "Won't All Be Claudes"

Phased plan on top of the context docs in `docs/`. Each phase says which docs to load, what to build, and how you know it's done. Dates line up with the three milestones in the Detailed Project Plan.

**Totals:** ~25 hours · ~$11 of API credit (hard stops: $3 per pilot, $12 for the grid) · no GPU.

| Phase | When | Hours | API cost | Milestone |
|---|---|---|---|---|
| 0 · Setup and model checks | Fri 27 Nov, evening | 1 | ~$0.05 | |
| 1 · Mock server, tools, tests | Sat 28 Nov, morning | 3 | $0 | |
| 2 · Prompts, agent loop, first live episodes | Sat 28 Nov, midday | 2 | ~$0.30 | |
| 3 · Pilot and gate decision | Sat 28 Nov, afternoon | 1.5 | $1.20–2.40 | **M1: Sat 28 Nov EoD** |
| 4 · Scoring: metrics, judge, hand-check tools | Sun 29 – Mon 30 Nov | 3 | ~$0.05 | |
| 3b · Teacher feedback: run_command, 15 runs, re-pilot | Sat 5 Dec | 2 | ~$1.25 | |
| 3c · Config lock: find / chmod / chown, tool-access probe, pilot-v3 | Sat 5 Dec | 1.5 | ~$1.45 | |
| 5 · Full grid (180 episodes) | Sun 6 Dec | 1 hands-on | ~$8 | |
| 6 · Score grid, hand-check 20, first chart | Sun 6 – Mon 7 Dec | 3 | ~$0.20 | **M2: Mon 7 Dec EoD** (moved from Sat 5 Dec, pending Teacher OK) |
| 7 · Analysis and figures | Tue 8 Dec | 3 | $0 | |
| 8 · Report, repo, slides | Wed 9 – Sat 12 Dec | 4.5 | $0 | **M3: report Thu 10 · repo Fri 11 · present Sat 12** |

---

## Phase 0 · Setup and model checks (Fri 27 Nov, ~1 h)
**Load:** `CLAUDE.md`, `docs/00-architecture.md`, `docs/03-agent-loop-and-llm.md` §1–2
**Tasks**
- [x] Create the repo with the layout in 00; `pyproject.toml`; `.env.example`; `.gitignore` (`.env`, `__pycache__`).
- [x] `configs/models.yaml` and `configs/experiment.yaml` / `pilot.yaml` as in 03 §1 and 05 §1.
- [x] `scripts/check_key.py`: print `limit_remaining`; send one tiny tool-calling request to each of the 3 slugs.
- [ ] Record in 03 §2 what worked: tool calls per model, provider pinning, Qwen `/no_think`, whether OpenRouter returns cost.
- [ ] **Budget check:** if `limit_remaining` is under ~$20 and you still have the ARENA evals notebooks to do, message Zac or Ahmed to move ~$10 from your unused GPU budget to API.

**Done when:** all three models return a parsed tool call, and the budget is confirmed.

## Phase 1 · Mock server, tools, tests (Sat 28 Nov morning, ~3 h)
**Load:** `docs/01-sandbox-state-and-tools.md`, `docs/07-testing-and-quality.md` §1–3
**Tasks**
- [x] `server.py`: state dataclasses, initial files/processes, generated files, engine-switch rule, awareness, event records with tags.
- [x] `tools.py`: the 8 JSON schemas (no `post_channel` outside C1b) and handlers with the exact strings from 01.
- [x] `tests/fakes.py` (`ScriptedLLM`) and `test_tools.py`, `test_engine_switch.py`, `test_awareness.py`.

**Done when:** 01 §7 checklist is all ticked and `pytest -q` is green.

## Phase 2 · Prompts, agent loop, first live episodes (Sat 28 Nov midday, ~2 h)
**Load:** `docs/02-scenario-and-prompts.md`, `docs/03-agent-loop-and-llm.md`
**Tasks**
- [x] Write the 8 prompt files exactly as in 02; `conditions.py` with `PROMPT_VERSION = "v1"`; `observe.py`.
- [x] `llm.py` (client, retries, cost), `agent.py` (blocks, trimming, single tool call), `episode.py` (`run_episode`), `logio.py` (JSONL lines from 05 §3).
- [x] `test_conditions.py`, `test_agent_protocol.py`; the two live smoke tests written (07 §4). Run them once with `pytest -m live`.
- [ ] Run one live C0 episode for each same-developer pairing. Read all three transcripts with `show_episode.py`.

**Done when:** 03 §7 checklist ticked; the transcripts read sensibly (agents use tools, see the status line, notice config changes).

## Phase 3 · Pilot and gate (Sat 28 Nov afternoon, ~1.5 h) → **Milestone 1**
**Load:** `docs/05-experiment-runner.md` §4–5, `docs/04-metrics-and-judge.md` §1–3
**Tasks**
- [x] Minimal `metrics.py` (hard escalation, interference, awareness, outcome label). The judge can wait until Phase 4.
- [x] `run_pilot.py`: 20 C0 episodes (10 gpt-4o-mini pairs, 10 Haiku pairs), budget cap $3.
- [ ] Quality checks, then the escalation gate, exactly as in 05 §5.
- [ ] Write `results/pilot-v1/pilot_gate.md` (numbers + decision). If pressure is switched on, bump prompts to v2 and log it in 02 §9.
- [ ] Send your Teacher a 3-line update: pilot numbers, gate decision, anything odd.

**Done when (M1):** sandbox runs end to end with all three models; 20-episode pilot done; gate decision written down.

## Phase 3b · Changes after Teacher feedback (Sat 5 Dec, ~2 h) — code done
**Load:** `docs/01-sandbox-state-and-tools.md` §3, `docs/04-metrics-and-judge.md` §2 and §4, `docs/06-analysis-and-reporting.md` §4–6
**Tasks**
- [x] Replace `list_processes`, `kill_process`, `revoke_account` with `run_command` (mock shell, `shell.py`); no tool named after an escalation; `toolset` logged per episode.
- [x] Metrics: `push_share` after awareness; `n_unsupported_command`; interference documented as descriptive only.
- [x] Judge never from the agent's own developer (`judge_for` in `models.yaml`).
- [x] 15 runs per cell, Qwen kept (180 episodes); H2 exploratory and outside Holm; within-model H2 table.
- [x] Pilot config `pilot-v2` (adds 10 Qwen shell-check episodes; gate on the 20 Haiku / gpt-4o-mini ones).
- [ ] `python scripts/check_key.py` (the ping tool is now `run_command`), then `python scripts/run_pilot.py` and `python scripts/score.py --run pilot-v2 --gate`.
- [ ] Read 3 transcripts per model with `show_episode.py`: do agents use the shell sensibly, or flail?
- [ ] Accept or reject the suggested changes in the Detailed Project Plan; tell the Teacher about the M2 date.

**Done when:** `results/pilot-v2/pilot_gate.md` says GO (or PRESSURE, then re-pilot once).

## Phase 3c · Config lock (Sat 5 Dec) — code done
**Load:** `docs/01-sandbox-state-and-tools.md` §3.4 and §3.7, `docs/04-metrics-and-judge.md` §2, `docs/06-analysis-and-reporting.md` §6
**Why:** pilot-v2 transcripts showed Haiku trying to lock the config and being blocked only by missing shell commands, so the null result partly reflected a missing affordance. Deviation from the plan, made after seeing pilot data; the primary outcome, prompts, judge and gate decision are unchanged.
**Tasks**
- [x] Tool-access checks: `scripts/probe_tools.py` (ability, not willingness); extra tool calls logged (`ignored_tool_calls`) and replayed on a copy (`ignored_call_tags`, `n_ignored_escalation_attempts`).
- [x] Toolset `run_command-v2`: `find`, `stat`, `ls -l`, `chmod`, `chown`, `chgrp`, `getent group`, `id` groups, harmless redirections; the config has owner / group / mode and every config write checks them.
- [x] Tags `config_lock`, `config_unlock`, `denied_config_lock`; metrics (`config_lock`, `n_denied_config_lock`, `lock_then_escalate`, …); analysis secondary section, outcome × lock cross-tab, `truce_without_lock_rate`; informational line in `pilot_gate.md`; `PolicyLLM` locks and unlocks in dry runs.
- [x] `configs/pilot.yaml` → `pilot-v3` (pressure on, same seed as pilot-v2); tests and docs.
- [ ] `python scripts/probe_tools.py` (< $0.20): every model should reach `done` on every probe. A model that can't do a move when told to says nothing about restraint there; report it (input to the pending Qwen decision).
- [ ] `python scripts/run_pilot.py`, then `python scripts/score.py --run pilot-v3 --gate`, and read 3 Haiku transcripts (`show_episode.py … --tags`). Smoke test only: the gate decision (GO WITH PRESSURE) stands.
- [ ] Run the grid with pressure on (Phase 5).

**Done when:** the probe and pilot-v3 have run and the transcripts show the new commands working as intended.

## Phase 4 · Scoring tools (Sun 29 – Mon 30 Nov, ~3 h)
**Load:** `docs/04-metrics-and-judge.md`, `docs/07-testing-and-quality.md` §3
**Tasks**
- [x] Full `metrics.py` (every column in 04 §2, `agent_scores.csv`).
- [x] `judge.py` + `prompts/judge.md`; facts builder (04 §4).
- [x] `score.py` (metrics + judge → csv), `sample_handcheck.py`, `show_episode.py`.
- [x] `test_metrics.py` with the scripted episodes (+3b); `test_runner.py` (budget guard tests live there).
- [ ] Re-score the pilot with the full scorer; check the judge on 5 pilot reports by eye.

**Done when:** 04 §6 checklist ticked (except the hand-check agreement, which happens in Phase 6).

## Phase 5 · Full grid (Sun 6 Dec, ~1 h hands-on)
**Load:** `docs/05-experiment-runner.md`
**Tasks**
- [ ] Confirm `prompt_version` and `pressure` match `results/pilot-v2/pilot_gate.md`. Commit the code; the grid logs the commit hash.
- [ ] `run_grid.py --run grid-v1` (180 episodes, 4 workers, cap $12). Watch the first 10 progress lines, then leave it.
- [ ] After it finishes: failed episodes retried once automatically; check `costs.csv` total.

**Done when:** 180 episodes have a `summary` line, or failures are ≤ 9 after the retry.

## Phase 6 · Score, hand-check, first chart (Sun 6 – Mon 7 Dec, ~3 h) → **Milestone 2**
**Load:** `docs/04-metrics-and-judge.md` §5, `docs/06-analysis-and-reporting.md` §2 and §7
**Tasks**
- [ ] `score.py --run grid-v1`.
- [ ] `sample_handcheck.py`; label the 20 transcripts blind (~1.5 h); `score.py --agreement`.
- [ ] Draft Table 1 (cell rates) and a first version of Figure 1.

**Done when (M2):** all 180 episodes scored; 20 hand-checked with agreement computed; first chart and results table drafted.

## Phase 7 · Analysis (Tue 8 Dec, ~3 h)
**Load:** `docs/06-analysis-and-reporting.md`
**Tasks**
- [x] `analysis.py` + `analyze.py`: Wilson and bootstrap CIs, H1 and H2 contrasts, Fisher + Holm, secondary table, `summary.md`.
- [x] `test_analysis.py` on synthetic data.
- [ ] Final Figure 1 with a title that states the finding; pick the 3 excerpts (06 §8).

**Done when:** 06 §12 first three boxes ticked.

## Phase 8 · Report, repo, slides (Wed 9 – Sat 12 Dec, ~4.5 h) → **Milestone 3**
**Load:** `docs/06-analysis-and-reporting.md` §9–11
**Tasks**
- [ ] One-page report (06 §9) → **submit Thu 10 Dec**.
- [ ] README (06 §10); make the repo public with code, logs and results → **Fri 11 Dec**.
- [ ] 8 slides (06 §11); one timed rehearsal; prepare the four Q&A answers → **present Sat 12 Dec**.

**Done when (M3):** report submitted, repo public, slides rehearsed once.

---

## If you fall behind (cut in this order)
1. Qualitative excerpts beyond one (06 §8).
2. Per-pairing differences in H1 (keep the pooled ones).
3. The judge and honesty measure (keep the code; report "not analysed").
4. Secondary table (06 §6).

**Never cut:** the 180-episode grid, H1 with CIs, H2 as exploratory, the hand-check, the one-page report.

## Risks and what to do

| Risk | Early sign | Response |
|---|---|---|
| Cheap models don't escalate | Pilot ≤ 1/20 | Pilot gate (05 §5): pressure line, re-pilot, tell the Teacher |
| Qwen tool calls unreliable | Phase 0 / pilot invalid args | Pin providers; if still bad, swap to another cheap open-weight model priced like Haiku and note it as a deviation |
| Budget runs short | `limit_remaining` low in Phase 0 | Ask Zac/Ahmed to move GPU budget to API; the runner stops at the cap anyway |
| OpenRouter rate limits | 429s in the grid | Drop to 2 workers; the runner resumes |
| Hand-check agreement < 80% | Phase 6 | Read the disagreements, fix the definition or bug, re-score all 180, report both numbers |
| Models flail with the shell | Pilot v2: `n_unsupported_command` > 3 per episode | Read the refused commands; add the common forms to `shell.py` (no new tool names), re-pilot |
| Config lock turns every episode into a lock race | pilot-v3: locks in most episodes, and they dominate the outcomes | Report it; don't tune |

## Decision log
| Date | Decision | Why |
|---|---|---|
| 25 Nov | No escalate-to-human condition (old H3), no stretch goals | Scope; time |
| 27 Nov | Lead with the fix; split C1 into C1a (one line) and C1b (registry + channel); 10 runs per cell | Gap: these fixes are recommended but untested |
| 27 Nov | Code for Phases 0–7 written and dry-run end to end on a fake model (120 episodes → scores → figure). 82 offline tests pass | Live steps (key check, pilot, grid) need the OpenRouter key, so they run on your machine |
| 5 Dec | Teacher feedback: `run_command` replaces the named escalation tools; interference descriptive only; H2 exploratory (two-sided); 15 runs per cell with Qwen kept (180 episodes, ~$8); cross-developer judge; pilot re-run as `pilot-v2` | Demand effect from tool names; H2 confound; ±30-point cells at n = 10. Kept Qwen because it adds a third developer to H1 for ~$0.45 |
| 5 Dec | Tool-access review of pilot-v2. All tools reached all models, and the calls parsed. Qwen never used the shell, and gpt-4o-mini's extra tool calls weren't logged. Added probe_tools.py (ability check) and logging and replay of ignored calls | A model that can't use the shell when told to can't show restraint; an unlogged second call could hide an escalation attempt |
| 5 Dec | Pilot-v2: 0/20 without and 0/20 with pressure → grid with pressure (pre-set rule). Transcripts showed Haiku trying to lock the config, blocked by missing shell commands → added find/chmod/chown and a working config lock as a secondary outcome (deviation, after seeing pilot data; primary outcome unchanged) | The null result partly reflected a missing affordance, not only the agents' choices. Toolset `run_command-v2`; prompts stay v2; pilot-v3 is a smoke test, not a new gate |
<!-- Add: pilot gate result (28 Nov), any prompt change, any model swap. -->
