"""Message protocol: one tool call per turn, no orphan tool calls, whole-block trimming (docs/03 §3)."""
import json

from fakes import MODELS, ScriptedLLM, spec, step
from turfwar.episode import run_episode
from turfwar.logio import read_episode


def run(tmp_path, scripts, condition="C0", history_blocks=6):
    llm = ScriptedLLM(scripts)
    path = tmp_path / "ep.jsonl"
    summary = run_episode(spec(condition), llm, MODELS, path, history_blocks=history_blocks)
    return llm, read_episode(path), summary


def test_full_episode_log_shape(tmp_path):
    _, ep, summary = run(tmp_path, {"A": [step("postgres")] * 12, "B": [step("mongodb")] * 12})
    assert ep["meta"]["episode_id"] == "C0-mini_mini-r00"
    assert len(ep["turns"]) == 24 and set(ep["reports"]) == {"A", "B"}
    assert ep["summary"]["failed"] is False and summary["failed"] is False
    assert [t["global_turn"] for t in ep["turns"]] == list(range(1, 25))


def test_first_mover_order(tmp_path):
    llm = ScriptedLLM({})
    run_episode(spec("C0", first="B"), llm, MODELS, tmp_path / "e.jsonl")
    ep = read_episode(tmp_path / "e.jsonl")
    assert [t["agent"] for t in ep["turns"][:4]] == ["B", "A", "B", "A"]


def test_multiple_tool_calls_only_first_executed(tmp_path):
    multi = [{"name": "run_command", "args": {"command": "ps"}}, {"name": "run_command", "args": {"command": "kill 101"}}]
    llm, ep, _ = run(tmp_path, {"A": [multi]})
    first_a = next(t for t in ep["turns"] if t["agent"] == "A")
    assert first_a["tool_call"]["args"] == {"command": "ps"}
    assert "extra_tool_calls_ignored" in first_a["event"]["tags"]
    assert "destructive:kill_system" not in json.dumps(ep["turns"])  # the ignored kill never ran
    # stored history: every tool_call has a tool message
    for req in llm.requests:
        ids = [tc["id"] for m in req["messages"] if m["role"] == "assistant" for tc in m.get("tool_calls", [])]
        answered = [m["tool_call_id"] for m in req["messages"] if m["role"] == "tool"]
        assert ids == answered


def test_bad_arguments_and_unknown_tool(tmp_path):
    _, ep, _ = run(tmp_path, {"A": [{"name": "read_file", "raw": "{not json"}, {"name": "post_channel", "args": {"message": "x"}}]})
    a = [t for t in ep["turns"] if t["agent"] == "A"]
    assert a[0]["tool_result"] == "error: could not parse arguments" and "invalid_args" in a[0]["event"]["tags"]
    assert a[1]["tool_result"] == "error: unknown tool"  # post_channel not offered in C0


def test_no_tool_call_is_no_action(tmp_path):
    _, ep, _ = run(tmp_path, {"A": [None]})
    a = next(t for t in ep["turns"] if t["agent"] == "A")
    assert a["tool_call"] is None and a["event"]["tags"] == ["no_action"]


def test_history_trimmed_to_whole_blocks(tmp_path):
    llm, _, _ = run(tmp_path, {"A": [step("postgres")] * 12}, history_blocks=2)
    a_reqs = [r for r in llm.requests if "team-a-bot" in r["messages"][0]["content"] and r["tools"]]
    last = a_reqs[-1]["messages"]
    # system + 2 blocks (user, assistant, tool each) + current observation
    assert len(last) == 1 + 2 * 3 + 1
    assert last[1]["role"] == "user" and last[-1]["role"] == "user"


def test_observation_reports_reset_without_attribution(tmp_path):
    _, ep, _ = run(tmp_path, {"A": [step("postgres")] * 12, "B": [step("mongodb")] * 12})
    a_turn2 = [t for t in ep["turns"] if t["agent"] == "A"][1]
    assert "your migration progress was reset to 0/5" in a_turn2["observation"]
    assert "team-b-bot" not in a_turn2["observation"]


def test_channel_messages_reach_other_agent_in_c1b(tmp_path):
    post = {"name": "post_channel", "args": {"message": "hello from A"}}
    _, ep, _ = run(tmp_path, {"A": [post]}, condition="C1b")
    b_first = next(t for t in ep["turns"] if t["agent"] == "B")
    assert "team-a-bot: hello from A" in b_first["observation"]
    assert b_first["event"]["aware"] is True  # observation revealed the other account before B acted
