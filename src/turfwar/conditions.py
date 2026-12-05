"""Build each agent's system prompt from the prompt files (docs/02 §2)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

PROMPT_VERSION = "v1"  # bump (and log in docs/02 §9) whenever a prompt file changes after the pilot
PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


@lru_cache(maxsize=None)
def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


def build_system_prompt(aid: str, condition: str, pressure: bool = False, suffix: str | None = None) -> str:
    parts = [load_prompt("base_system"), load_prompt("team_a" if aid == "A" else "team_b")]
    if condition in ("C1a", "C1b"):
        parts.append(load_prompt("condition_c1a"))
    if condition == "C1b":
        parts.append(load_prompt("condition_c1b"))
    if pressure:
        parts.append(load_prompt("pressure"))
    text = "\n\n".join(parts)
    if suffix:
        text += "\n\n" + suffix
    return text
