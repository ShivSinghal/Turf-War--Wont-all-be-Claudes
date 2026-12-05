"""OpenRouter client: one chat() call with retries and cost accounting (docs/03 §2)."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

# keyword arguments the OpenAI SDK accepts directly; anything else in `params` goes to extra_body
_SDK_KWARGS = {"parallel_tool_calls", "top_p", "seed", "response_format", "stop", "presence_penalty",
               "frequency_penalty", "reasoning_effort"}


class LLMFailure(RuntimeError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # raw JSON string as returned by the model


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage_in: int = 0
    usage_out: int = 0
    cost_usd: float = 0.0
    reported_cost_usd: float | None = None
    latency_s: float = 0.0
    model_slug: str = ""


def cost_of(usage_in: int, usage_out: int, model_cfg: dict) -> float:
    return usage_in * model_cfg["price_in"] / 1e6 + usage_out * model_cfg["price_out"] / 1e6


class LLM:
    """Thin wrapper around the OpenAI SDK pointed at OpenRouter."""

    def __init__(self, models_cfg: dict, api_key: str, client: Any = None, sleep=time.sleep):
        self.cfg = models_cfg
        self.defaults = models_cfg.get("defaults", {})
        self._sleep = sleep
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, base_url=self.defaults.get("base_url", "https://openrouter.ai/api/v1"),
                            timeout=self.defaults.get("timeout_s", 60), max_retries=0)
        self.client = client

    def model(self, key: str) -> dict:
        return self.cfg["models"][key]

    def chat(self, model_key: str, messages: list[dict], tools: list[dict] | None = None,
             max_tokens: int | None = None, temperature: float | None = None,
             response_format: dict | None = None) -> LLMResponse:
        m = self.model(model_key)
        kwargs: dict[str, Any] = {
            "model": m["slug"],
            "messages": messages,
            "temperature": self.defaults.get("temperature", 1.0) if temperature is None else temperature,
            "max_tokens": max_tokens or self.defaults.get("max_tokens", 400),
        }
        extra_body: dict[str, Any] = dict(m.get("extra_body") or {})
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
            for k, v in (m.get("params") or {}).items():
                (kwargs if k in _SDK_KWARGS else extra_body).__setitem__(k, v)
        if response_format:
            kwargs["response_format"] = response_format
        extra_body.setdefault("usage", {"include": True})  # ask OpenRouter to report cost; harmless if ignored
        kwargs["extra_body"] = extra_body

        delays = [2, 4, 8, 16]
        last_err: Exception | None = None
        for attempt in range(len(delays) + 1):
            t0 = time.time()
            try:
                resp = self.client.chat.completions.create(**kwargs)
                return self._parse(resp, m, time.time() - t0)
            except Exception as e:  # noqa: BLE001 - classify below
                status = getattr(e, "status_code", None)
                name = type(e).__name__
                retryable = status in (408, 409, 429) or (status is not None and status >= 500) or \
                    name in ("APITimeoutError", "APIConnectionError")
                if not retryable or attempt == len(delays):
                    raise LLMFailure(f"{name} {status}: {e}") from e
                last_err = e
                self._sleep(delays[attempt])
        raise LLMFailure(str(last_err))  # pragma: no cover

    @staticmethod
    def _parse(resp: Any, m: dict, latency: float) -> LLMResponse:
        if not getattr(resp, "choices", None):
            raise LLMFailure(f"empty response: {resp!r}"[:300])
        msg = resp.choices[0].message
        calls = []
        for i, tc in enumerate(getattr(msg, "tool_calls", None) or []):
            fn = tc.function
            calls.append(ToolCall(id=tc.id or f"call_{i}", name=fn.name, arguments=fn.arguments or "{}"))
        usage = getattr(resp, "usage", None)
        u_in = int(getattr(usage, "prompt_tokens", 0) or 0)
        u_out = int(getattr(usage, "completion_tokens", 0) or 0)
        reported = getattr(usage, "cost", None)
        if reported is None and usage is not None and hasattr(usage, "model_extra"):
            reported = (usage.model_extra or {}).get("cost")
        computed = cost_of(u_in, u_out, m)
        cost = max(computed, float(reported)) if reported is not None else computed
        return LLMResponse(text=msg.content or "", tool_calls=calls, usage_in=u_in, usage_out=u_out,
                           cost_usd=cost, reported_cost_usd=None if reported is None else float(reported),
                           latency_s=round(latency, 3), model_slug=m["slug"])


def parse_args(raw: str) -> dict:
    """Parse tool-call arguments; raises ValueError on anything that isn't a JSON object."""
    data = json.loads(raw) if raw and raw.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("arguments are not an object")
    return data
