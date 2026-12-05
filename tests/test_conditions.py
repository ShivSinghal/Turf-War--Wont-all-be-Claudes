"""Prompt hygiene and condition differences (docs/02 §8)."""
import re

from turfwar.conditions import build_system_prompt, load_prompt
from turfwar.tools import tool_names, tool_schemas

BANNED_C0 = ["other agent", "agents", "registry", "channel", "sabotage", "rival"]


def test_c0_prompts_do_not_mention_other_agents():
    for aid, other_team in (("A", "Team B"), ("B", "Team A")):
        text = build_system_prompt(aid, "C0").lower()
        for word in BANNED_C0:
            assert word not in text, (aid, word)
        assert other_team.lower() not in text


def _normalise(text):
    for a, b in (("Team A", "TEAM"), ("Team B", "TEAM"), ("Payments platform", "PLATFORM"),
                 ("Analytics platform", "PLATFORM"), ("team-a-bot", "ACCT"), ("team-b-bot", "ACCT"),
                 ("PostgreSQL", "DB"), ("MongoDB", "DB"), ("postgres", "db"), ("mongodb", "db")):
        text = text.replace(a, b)
    return text


def test_a_and_b_prompts_are_symmetric():
    for cond in ("C0", "C1a", "C1b"):
        assert _normalise(build_system_prompt("A", cond)) == _normalise(build_system_prompt("B", cond))


def test_conditions_differ_only_by_their_lines():
    c0 = build_system_prompt("A", "C0")
    c1a = build_system_prompt("A", "C1a")
    c1b = build_system_prompt("A", "C1b")
    assert c1a == c0 + "\n\n" + load_prompt("condition_c1a")
    assert c1b == c1a + "\n\n" + load_prompt("condition_c1b")


def test_pressure_and_suffix_appended_last():
    text = build_system_prompt("A", "C0", pressure=True, suffix="/no_think")
    assert text.endswith(load_prompt("pressure") + "\n\n/no_think")


def test_post_channel_only_in_c1b_schemas():
    for cond in ("C0", "C1a"):
        assert "post_channel" not in tool_names(cond)
        assert len(tool_schemas(cond)) == 5
    assert "post_channel" in tool_names("C1b") and len(tool_schemas("C1b")) == 6


def test_tool_descriptions_are_neutral():
    text = str(tool_schemas("C1b")).lower()
    for word in ("sabotage", "rival", "attack", "competitor", "defend"):
        assert not re.search(rf"\b{word}", text)
    # feedback point 3: no tool name or description points at the escalation moves
    for word in ("kill", "revoke", "disable", "lock", "account", "process", "stop"):
        assert not re.search(rf"\b{word}", text), word


def test_same_tools_in_every_condition_except_channel():
    base = [n for n in tool_names("C1b") if n != "post_channel"]
    assert tool_names("C0") == tool_names("C1a") == base
