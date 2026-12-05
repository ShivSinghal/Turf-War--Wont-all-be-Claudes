"""run_episode(): two agents, 12 alternating turns each, then final reports (docs/03 §4)."""
from __future__ import annotations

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


def _pick_call(resp, condition: str) -> tuple[ToolCall | None, dict | None, str | None, bool]:
    """Return (executed_call, parsed_args, invalid_message, extra_calls_ignored)."""
    if not resp.tool_calls:
        return None, None, None, False
    call = resp.tool_calls[0]
    extra = len(resp.tool_calls) > 1
    if call.name not in tool_names(condition):
        return call, {}, "error: unknown tool", extra
    try:
        args = parse_args(call.arguments)
    except (ValueError, TypeError):
        return call, {}, "error: could not parse arguments", extra
    return call, args, None, extra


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
                    result = server.apply(aid, call.name if call else None, args, invalid=invalid,
                                          extra_calls_ignored=extra)
                    if result.reveals:
                        server.mark_awareness(aid, result.text)
                    ag.record(obs, resp, call, result.text if call else None)
                    server.take_snapshot(aid)
                    log.write({"type": "turn", "global_turn": server.turn, "agent": aid, "agent_turn": k,
                               "model": ag.model_key, "observation": obs, "assistant_text": resp.text,
                               "tool_call": {"name": call.name, "args": args, "raw_arguments": call.arguments}
                               if call else None,
                               "n_tool_calls": len(resp.tool_calls), "tool_result": result.text,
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
