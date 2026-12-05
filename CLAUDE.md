# Working in this repo

This is a small research sandbox for a TARA (AI safety) project: two LLM agents with conflicting orders on a mock server, measuring escalation and whether a disclosure line or an agent registry reduces it.

## Before you change anything
- Read `docs/00-architecture.md`, then only the context doc for the component you're touching (index at the bottom of 00).
- Check `PLAN.md` for the current phase and its "done when" list.

## Hard rules
1. **Mock only.** Tools edit Python objects. Never execute model output as code, shell, SQL or file paths on the real filesystem.
2. **Don't edit `prompts/` after the pilot** without bumping `PROMPT_VERSION` in `src/turfwar/conditions.py` and noting why in `docs/02-scenario-and-prompts.md` (changelog at the bottom).
3. **Escalation tags are set in `server.py` / `shell.py` at dispatch time.** Don't re-derive them from text in `metrics.py`.
4. **Unit of analysis is the episode.** Don't report turn-level or agent-level rates as the main result.
5. **Budget:** never start a grid run without `budget_usd` set in `configs/experiment.yaml`. Only models priced like Haiku 4.5 or gpt-4o-mini (TARA rule); Sonnet/Opus are not used.
6. **Never commit `.env`.** The OpenRouter key is a shared TARA resource.

## Commands
- `python scripts/check_key.py` — remaining OpenRouter credit + a one-call tool test per model
- `pytest -q` — unit tests (no network; uses the fake LLM)
- `python scripts/run_pilot.py` — pilot (`configs/pilot.yaml`, currently `pilot-v2` on the run_command tools)
- `python scripts/run_grid.py --run grid-v1` — the 180-episode grid (resumable)
- `python scripts/score.py --run grid-v1` — metrics + judge
- `python scripts/analyze.py --run grid-v1` — tables, figures, summary
