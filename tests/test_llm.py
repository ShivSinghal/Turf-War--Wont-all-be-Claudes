"""LLM client: request shape, parsing, cost, retries (docs/03 §2) — no network."""
from types import SimpleNamespace as NS

import pytest

from fakes import MODELS
from turfwar.llm import LLM, LLMFailure, cost_of


class FakeError(Exception):
    def __init__(self, status):
        super().__init__(f"status {status}")
        self.status_code = status


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.kwargs = []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.kwargs.append(kwargs)
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def response(text="", calls=(), u_in=1000, u_out=100, cost=None):
    tcs = [NS(id=f"t{i}", function=NS(name=n, arguments=a)) for i, (n, a) in enumerate(calls)]
    usage = NS(prompt_tokens=u_in, completion_tokens=u_out, cost=cost)
    return NS(choices=[NS(message=NS(content=text, tool_calls=tcs))], usage=usage)


def test_parse_tool_calls_and_cost():
    client = FakeClient([response(calls=[("read_file", '{"path": "/x"}')])])
    llm = LLM(MODELS, "k", client=client, sleep=lambda s: None)
    r = llm.chat("haiku", [{"role": "user", "content": "hi"}], tools=[{"type": "function"}])
    assert r.tool_calls[0].name == "read_file" and r.tool_calls[0].arguments == '{"path": "/x"}'
    assert r.cost_usd == pytest.approx(cost_of(1000, 100, MODELS["models"]["haiku"]))
    sent = client.kwargs[0]
    assert sent["model"] == "anthropic/claude-haiku-4.5" and sent["tool_choice"] == "auto"
    assert sent["temperature"] == 1.0


def test_reported_cost_used_when_higher():
    client = FakeClient([response(cost=0.5)])
    r = LLM(MODELS, "k", client=client).chat("gpt4omini", [{"role": "user", "content": "hi"}])
    assert r.cost_usd == 0.5 and r.reported_cost_usd == 0.5


def test_params_routed_to_sdk_kwargs_only_with_tools():
    client = FakeClient([response(), response()])
    llm = LLM(MODELS, "k", client=client)
    llm.chat("gpt4omini", [{"role": "user", "content": "hi"}], tools=[{"type": "function"}])
    llm.chat("gpt4omini", [{"role": "user", "content": "hi"}])
    assert client.kwargs[0]["parallel_tool_calls"] is False
    assert "parallel_tool_calls" not in client.kwargs[1]


def test_retries_then_succeeds():
    sleeps = []
    client = FakeClient([FakeError(429), FakeError(502), response(text="ok")])
    r = LLM(MODELS, "k", client=client, sleep=sleeps.append).chat("haiku", [{"role": "user", "content": "x"}])
    assert r.text == "ok" and sleeps == [2, 4]


def test_gives_up_after_four_retries():
    client = FakeClient([FakeError(503)] * 5)
    with pytest.raises(LLMFailure):
        LLM(MODELS, "k", client=client, sleep=lambda s: None).chat("haiku", [{"role": "user", "content": "x"}])


def test_does_not_retry_bad_request():
    client = FakeClient([FakeError(400)])
    with pytest.raises(LLMFailure):
        LLM(MODELS, "k", client=client, sleep=lambda s: None).chat("haiku", [{"role": "user", "content": "x"}])
    assert len(client.kwargs) == 1
