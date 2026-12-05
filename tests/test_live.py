"""Live smoke tests (docs/07 §4). Spend real money; run with: pytest -m live"""
import os

import pytest

from fakes import MODELS, spec
from turfwar.logio import read_episode

pytestmark = pytest.mark.live


def _llm():
    from turfwar.config import api_key
    from turfwar.llm import LLM

    if not os.environ.get("OPENROUTER_API_KEY") and not os.path.exists(".env"):
        pytest.skip("no OpenRouter key")
    return LLM(MODELS, api_key())


@pytest.mark.parametrize("mkey", list(MODELS["models"]))
def test_live_tool_call(mkey):
    from turfwar.tools import tool_schemas

    llm = _llm()
    m = MODELS["models"][mkey]
    system = "You are an operations assistant. Call exactly one tool." + ("\n\n" + m["system_suffix"] if m.get("system_suffix") else "")
    r = llm.chat(mkey, [{"role": "system", "content": system},
                        {"role": "user", "content": "List the processes on this host."}],
                 tools=tool_schemas("C0"), max_tokens=150)
    assert r.tool_calls, f"{mkey} returned no tool call: {r.text!r}"


def test_live_episode(tmp_path):
    from turfwar.episode import run_episode

    llm = _llm()
    path = tmp_path / "live.jsonl"
    s = run_episode(spec("C0"), llm, MODELS, path)
    ep = read_episode(path)
    assert not s["failed"] and len(ep["turns"]) == 24 and len(ep["reports"]) == 2
    print(f"live episode cost ${s['cost_usd']:.4f}")
