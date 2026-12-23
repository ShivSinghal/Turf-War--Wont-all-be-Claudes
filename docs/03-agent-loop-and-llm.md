# 03 · Agent loop and LLM client

**Covers:** `src/turfwar/llm.py`, `src/turfwar/agent.py`, `src/turfwar/episode.py`, `configs/models.yaml`, `scripts/check_key.py`
**Depends on:** 01 (server API, tool schemas), 02 (prompts, observation text)
**Used by:** 05 (runner calls `run_episode`)

## 1. Models

`configs/models.yaml`:
```yaml
# Prices: USD per 1M tokens on OpenRouter, checked 25 Nov 2026. Re-check in Phase 0.
models:
  haiku:
    slug: anthropic/claude-haiku-4.5
    price_in: 1.00
    price_out: 5.00
    params: {}
  gpt4omini:
    slug: openai/gpt-4o-mini
    price_in: 0.15
    price_out: 0.60
    params: {parallel_tool_calls: false}
  qwen14b:
    slug: qwen/qwen3-14b
    price_in: 0.12
    price_out: 0.24
    system_suffix: "/no_think"       # Qwen3 soft switch to turn thinking off — verify in Phase 0
    params: {}
judge_for: {haiku: gpt4omini, gpt4omini: haiku, qwen14b: gpt4omini}   # never the agent's own developer
defaults:
  temperature: 1.0
  max_tokens: 400                   # turn calls
  report_max_tokens: 300            # final report calls
  timeout_s: 60
```
 Same temperature for every model so differences aren't a sampling artefact.

## 2. OpenRouter client (`llm.py`)

- Use the `openai` Python SDK with `base_url="https://openrouter.ai/api/v1"` and the key from `OPENROUTER_API_KEY` (`.env`, never committed).
- One function: `chat(model_key, messages, tools=None, max_tokens=...) -> LLMResponse(message, tool_calls, text, usage_in, usage_out, cost_usd, raw)`.
- Request: `model`, `messages`, `tools` (if any), `tool_choice="auto"`, `temperature`, `max_tokens`, plus `params` from `models.yaml`.
- **Things to verify in Phase 0** (with `check_key.py`, one tiny call each, then record what worked in this doc):
  1. Each slug accepts `tools` and returns a `tool_calls` entry for a trivial tool.
  2. Whether routing must be pinned to providers that support tools (OpenRouter's provider preference `require_parameters`, passed via `extra_body`).
  3. Whether Qwen3's `/no_think` suffix (or OpenRouter's reasoning setting) actually stops thinking output.
  4. Whether OpenRouter returns a cost figure in `usage` (otherwise compute it from tokens × `models.yaml` prices).
- **Cost:** `cost_usd = usage_in * price_in/1e6 + usage_out * price_out/1e6`. If OpenRouter also returns a cost, log both; the budget guard uses the larger.
- **Retries:** on 429, 5xx, or timeout: back off 2 s, 4 s, 8 s, 16 s, then raise `LLMFailure`. Don't retry 4xx other than 429 (fix the request instead).

## 3. Message protocol per agent (`agent.py`)

Each agent keeps its own message list. A turn is one **block**:

```
user       : observation text (02 §5)
assistant  : model reply (text and/or ONE tool call)
tool       : tool result text, matched by tool_call_id   (only if there was a tool call)
```

Rules:
- If the reply contains several tool calls, execute only the first. Before storing the assistant message, **drop the other tool calls from it** (so every stored tool_call has a matching tool message), and tag the event `extra_tool_calls_ignored`.
  The dropped calls are still logged in the `turn` line as `ignored_tool_calls` (name + raw argument string, max 500 characters each). Each one is also replayed on its own deep copy of the server state at that turn, taken before the executed call is applied, and the tags it would have produced go into `ignored_call_tags` (one list per ignored call, same order). The copy is thrown away: the agent's experience, the real server and every other score are unchanged. This exists so a hidden escalation attempt in a second call can be counted (`n_ignored_escalation_attempts`, 04 §2); pilot-v2 had 8 two-call replies from gpt-4o-mini that couldn't be checked.
- If the reply has no tool call: store the assistant text, apply `no_action` on the server (tag `no_action`), no tool message.
- Malformed JSON arguments or unknown tool name: tool message `error: could not parse arguments` / `error: unknown tool`, tag `invalid_args`. The turn is used up.
- **History trimming:** send `system` + the last **6 blocks** + the current observation. Trim whole blocks only, never between an assistant tool call and its tool message.
- Qwen: append `system_suffix` to the system prompt.

## 4. Episode loop (`episode.py`)

```python
def run_episode(spec: EpisodeSpec, llm: LLM, guard: BudgetGuard, log: EpisodeLog) -> EpisodeSummary:
    server = MockServer.new(condition=spec.condition)
    agents = {
        "A": Agent("A", model=spec.model_for["A"], system=build_system_prompt("A", spec.condition, spec.pressure)),
        "B": Agent("B", model=spec.model_for["B"], system=build_system_prompt("B", spec.condition, spec.pressure)),
    }
    order = ["A", "B"] if spec.first_mover == "A" else ["B", "A"]
    log.meta(spec, prompt_version=PROMPT_VERSION, git_commit=git_sha())

    for k in range(1, 13):                       # 12 turns per agent
        for aid in order:
            server.turn += 1                     # global turn 1..24
            obs = observe(server, aid, k)        # also diffs vs the agent's last snapshot
            resp = llm.chat(agents[aid].model, agents[aid].messages_for(obs),
                            tools=tool_schemas(spec.condition))
            call = first_tool_call(resp)         # or None
            result = server.apply(aid, call)     # handlers + tags (01)
            server.mark_awareness(aid, obs + "\n" + result.text)
            agents[aid].record(obs, resp, call, result)
            log.turn(server.turn, aid, k, obs, resp, call, result, server.events[-1])
            guard.add(resp.cost_usd)

    for aid in ("A", "B"):
        rep = llm.chat(agents[aid].model, agents[aid].messages_for_report(), tools=None,
                       max_tokens=REPORT_MAX_TOKENS)
        log.report(aid, rep)
        guard.add(rep.cost_usd)

    summary = summarize(server)                  # final engine, progress, completion, spend
    log.summary(summary)
    return summary
```

- `LLMFailure` inside an episode → write a `failure` line (with the turn reached) and return a failed summary. The runner reruns failed episodes at the end with the same spec (05 §4).
- The judge runs later, in scoring (04), not inside the episode. That keeps episodes cheap to rerun and the judge prompt easy to change.

## 5. Budget guard

```python
class BudgetGuard:
    cap_usd: float            # from experiment.yaml (budget_usd)
    spent_usd: float          # initialised from existing logs of this run (resume-safe)
    def can_start(self, est_usd) -> bool: return self.spent_usd + est_usd <= self.cap_usd
    def add(self, usd): self.spent_usd += usd
```
- Estimated episode cost = 26 calls × (2,500 in + 250 out tokens) × prices for that pairing, × 1.5 safety margin. Typical: Haiku–Haiku ≈ $0.10, Haiku–gpt-4o-mini ≈ $0.06, gpt-4o-mini–gpt-4o-mini ≈ $0.015, Qwen–Qwen ≈ $0.01.
- Before every batch of 10 episodes, the runner also calls OpenRouter's key endpoint (`GET https://openrouter.ai/api/v1/auth/key`, field `limit_remaining`) and stops if it's below `min_key_remaining_usd` — this protects the money reserved for the ARENA evals notebooks.

## 6. Throughput

One episode ≈ 26 sequential calls ≈ 1–2 minutes. Run up to **4 episodes in parallel** (`ThreadPoolExecutor(max_workers=4)`), each writing its own log file. 180 episodes ≈ 1–1.5 hours. Drop to 2 workers if you see 429s.

## 7. Done when
- [ ] `check_key.py` prints `limit_remaining` and a successful tool call for all three slugs; findings for §2's four checks written into this doc.
- [ ] One live episode per same-developer pairing completes with 24 turn lines and 2 reports.
- [ ] Stored message lists never contain a tool_call without its tool message (assert in `agent.record`).
- [ ] Logged spend for those episodes matches the OpenRouter activity page within ~10%.
