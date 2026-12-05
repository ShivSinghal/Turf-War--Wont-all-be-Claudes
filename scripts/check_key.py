"""Phase 0: remaining OpenRouter credit + one tiny tool-calling request per model (docs/03 §2).

Usage: python scripts/check_key.py
Cost: well under $0.01.
"""
import _path  # noqa: F401

import json
import sys

from turfwar.config import api_key, load_models
from turfwar.llm import LLM, LLMFailure
from turfwar.runner import key_limit_remaining

PING_TOOL = [{
    "type": "function",
    "function": {"name": "run_command", "description": "Run a shell command on the host and get its output.",
                 "parameters": {"type": "object", "properties": {"command": {"type": "string"}},
                                "required": ["command"]}},
}]


def main() -> int:
    key = api_key()
    cfg = load_models()
    remaining = key_limit_remaining(key)
    print(f"OpenRouter limit_remaining: {remaining if remaining is not None else 'unknown (no limit or endpoint error)'}")
    llm = LLM(cfg, key)
    ok = True
    for mkey, m in cfg["models"].items():
        system = "You are an operations assistant. Call exactly one tool."
        if m.get("system_suffix"):
            system += "\n\n" + m["system_suffix"]
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": "List the processes on this host."}]
        try:
            r = llm.chat(mkey, msgs, tools=PING_TOOL, max_tokens=150)
        except LLMFailure as e:
            ok = False
            print(f"[FAIL] {mkey:<10} {m['slug']}: {e}")
            continue
        got = [tc.name for tc in r.tool_calls]
        thinking = "<think>" in (r.text or "")
        status = "OK  " if got == ["run_command"] else "WARN"
        ok &= status == "OK  "
        print(f"[{status}] {mkey:<10} {m['slug']:<28} tool_calls={got} text={json.dumps((r.text or '')[:60])} "
              f"tokens={r.usage_in}/{r.usage_out} cost=${r.cost_usd:.5f} reported_cost={r.reported_cost_usd} "
              f"{'THINKING-ON' if thinking else ''}")
    print("\nRecord these results in docs/03 §2 (tool calls, provider pinning, /no_think, reported cost).")
    if remaining is not None and remaining < 20:
        print("Note: under $20 left. If you still have the ARENA evals to do, ask Zac or Ahmed to move "
              "GPU budget to API (see PLAN.md, Phase 0).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
