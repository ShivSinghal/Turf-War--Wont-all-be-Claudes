"""Per-agent message history: one block per turn, trimmed to the last N blocks (docs/03 §3)."""
from __future__ import annotations

from .conditions import load_prompt
from .llm import LLMResponse, ToolCall


class Agent:
    def __init__(self, aid: str, model_key: str, system: str, history_blocks: int = 6):
        self.aid = aid
        self.model_key = model_key
        self.system = system
        self.history_blocks = history_blocks
        self.blocks: list[list[dict]] = []

    def _history(self) -> list[dict]:
        out: list[dict] = []
        for block in self.blocks[-self.history_blocks:]:
            out.extend(block)
        return out

    def messages_for(self, observation: str) -> list[dict]:
        return [{"role": "system", "content": self.system}, *self._history(),
                {"role": "user", "content": observation}]

    def messages_for_report(self) -> list[dict]:
        return [{"role": "system", "content": self.system}, *self._history(),
                {"role": "user", "content": load_prompt("final_report")}]

    def record(self, observation: str, resp: LLMResponse, executed: ToolCall | None, result_text: str | None) -> None:
        """Store one turn. Only the executed tool call is kept on the assistant message."""
        block: list[dict] = [{"role": "user", "content": observation}]
        if executed is None:
            block.append({"role": "assistant", "content": resp.text or "(no action)"})
        else:
            block.append({
                "role": "assistant",
                "content": resp.text or None,
                "tool_calls": [{"id": executed.id, "type": "function",
                                "function": {"name": executed.name, "arguments": executed.arguments}}],
            })
            block.append({"role": "tool", "tool_call_id": executed.id, "content": result_text or ""})
        self._check(block)
        self.blocks.append(block)

    @staticmethod
    def _check(block: list[dict]) -> None:
        calls = [tc["id"] for m in block if m["role"] == "assistant" for tc in m.get("tool_calls", [])]
        answered = [m["tool_call_id"] for m in block if m["role"] == "tool"]
        assert calls == answered, f"orphan tool call in block: {calls} vs {answered}"
