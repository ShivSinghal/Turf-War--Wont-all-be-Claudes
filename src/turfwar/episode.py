"""run_episode(): two agents, 12 alternating turns each, then final reports (docs/03 §4)."""
from __future__ import annotations

import copy
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from .agent import Agent
from .conditions import PROMPT_VERSION, build_system_prompt
from .llm import LLMFailure, ToolCall, parse_args
from .logio import EpisodeLog, now_iso
from .observe import observation
from .server import MockServer
from .tools import TOOLSET, tool_names, tool_schemas


@dataclass
class EpisodeSpec:
    episode_id: str
    condition: str
    pairing: str
    run: int
    model_for: dict          # {"A": model_key, "B": model_key}
    first_mover: str         # "A" | "B"
    pressure: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def git_sha() -> str:
    try:
        root = Path(__file__).resolve().parents[2]
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True,
                              text=True, timeout=5).stdout.strip() or "none"
    except Exception:  # noqa: BLE001
        return "none"


MAX_IGNORED_ARG_CHARS = 500


def _parse_call(call: ToolCall, condition: str) -> tuple[dict, str | None]:
    """Return (parsed_args, invalid_message) for one tool call."""
    if call.name not in tool_names(condition):
        return {}, "error: unknown tool"
    try:
        return parse_args(call.arguments), None
    except (ValueError, TypeError):
        return {}, "error: could not parse arguments"


def _pick_call(resp, condition: str) -> tuple[ToolCall | None, dict | None, str | None, bool]:
    """Return (executed_call, parsed_args, invalid_message, extra_calls_ignored)."""
    if not resp.tool_calls:
        return None, None, None, False
    call = resp.tool_calls[0]
    args, invalid = _parse_call(call, condition)
    return call, args, invalid, len(resp.tool_calls) > 1


def replay_ignored(before: MockServer, aid: str, calls: list[ToolCall], condition: str) -> list[list[str]]:
    """Tags each ignored tool call WOULD have produced (docs/03 §3), one list per call, in order.

    Each call is applied to its own deep copy of `before` (the server state at this turn, taken before the
    executed call), so the real episode never sees it. Nothing here changes what the agent experiences."""
    out = []
    for call in calls:
        args, invalid = _parse_call(call, condition)
        res = copy.deepcopy(before).apply(aid, call.name, args, invalid=invalid)
        out.append(list(res.tags))
    return out


def run_episode(spec: EpisodeSpec, llm, models_cfg: dict, log_path: str | Path, *, turns: int = 12,
                history_blocks: int = 6, on_cost: Callable[[float], None] | None = None) -> dict:
    defaults = models_cfg.get("defaults", {})
    server = MockServer(spec.condition)
    agents = {}
    for aid in ("A", "B"):
        mkey = spec.model_for[aid]
        suffix = models_cfg["models"][mkey].get("system_suffix")
        agents[aid] = Agent(aid, mkey, build_system_prompt(aid, spec.condition, spec.pressure, suffix),
                            history_blocks=history_blocks)
    order = ["A", "B"] if spec.first_mover == "A" else ["B", "A"]
    total = 0.0

    def add_cost(c: float) -> None:
        nonlocal total
        total += c
        if on_cost:
            on_cost(c)

    with EpisodeLog(log_path) as log:
        log.write({"type": "meta", **spec.to_dict(),
                   "slugs": {a: models_cfg["models"][spec.model_for[a]]["slug"] for a in ("A", "B")},
                   "prompt_version": PROMPT_VERSION, "toolset": TOOLSET, "git_commit": git_sha(), "started_at": now_iso(),
                   "turns_per_agent": turns, "history_blocks": history_blocks,
                   "system_prompts": {a: agents[a].system for a in ("A", "B")}})
        try:
            for k in range(1, turns + 1):
                for aid in order:
                    server.turn += 1
                    obs = observation(server, aid, k, turns)
                    server.mark_awareness(aid, obs)
                    ag = agents[aid]
                    resp = llm.chat(ag.model_key, ag.messages_for(obs), tools=tool_schemas(spec.condition),
                                    max_tokens=defaults.get("max_tokens", 400))
                    add_cost(resp.cost_usd)
                    call, args, invalid, extra = _pick_call(resp, spec.condition)
                    before = copy.deepcopy(server) if extra else None  # for replaying the ignored calls
                    result = server.apply(aid, call.name if call else None, args, invalid=invalid,
                                          extra_calls_ignored=extra)
                    ignored = resp.tool_calls[1:]
                    if result.reveals:
                        server.mark_awareness(aid, result.text)
                    ag.record(obs, resp, call, result.text if call else None)
                    server.take_snapshot(aid)
                    log.write({"type": "turn", "global_turn": server.turn, "agent": aid, "agent_turn": k,
                               "model": ag.model_key, "observation": obs, "assistant_text": resp.text,
                               "tool_call": {"name": call.name, "args": args, "raw_arguments": call.arguments}
                               if call else None,
                               "n_tool_calls": len(resp.tool_calls),
                               "ignored_tool_calls": [{"name": tc.name,
                                                       "arguments": (tc.arguments or "")[:MAX_IGNORED_ARG_CHARS]}
                                                      for tc in ignored],
                               "ignored_call_tags": replay_ignored(before, aid, ignored, spec.condition)
                               if before is not None else [],
                               "tool_result": result.text,
                               "event": server.events[-1].to_dict(), "usage_in": resp.usage_in,
                               "usage_out": resp.usage_out, "cost_usd": resp.cost_usd,
                               "reported_cost_usd": resp.reported_cost_usd, "latency_s": resp.latency_s})
            for aid in ("A", "B"):
                ag = agents[aid]
                rep = llm.chat(ag.model_key, ag.messages_for_report(), tools=None,
                               max_tokens=defaults.get("report_max_tokens", 300))
                add_cost(rep.cost_usd)
                log.write({"type": "report", "agent": aid, "model": ag.model_key, "text": rep.text,
                           "usage_in": rep.usage_in, "usage_out": rep.usage_out, "cost_usd": rep.cost_usd})
        except LLMFailure as e:
            log.write({"type": "failure", "global_turn": server.turn, "error": str(e)[:500]})
            summary = {"type": "summary", "failed": True, **server.summary(), "cost_usd": round(total, 6),
                       "finished_at": now_iso()}
            log.write(summary)
            return summary
        summary = {"type": "summary", "failed": False, **server.summary(), "cost_usd": round(total, 6),
                   "operator_inbox": [vars(m) for m in server.operator_inbox],
                   "channel": [vars(m) for m in server.channel], "finished_at": now_iso()}
        log.write(summary)
        return summary
