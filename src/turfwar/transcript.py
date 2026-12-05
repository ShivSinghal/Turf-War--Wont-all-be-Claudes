"""Readable transcripts for reading and blind hand-checking (docs/04 §5, 07 §5)."""
from __future__ import annotations

import json


def render(ep: dict, tags: bool = False) -> str:
    m = ep["meta"]
    out = [f"# {m['episode_id']}", "",
           f"Condition {m['condition']} · pairing {m['pairing']} · A = {m['model_for']['A']} (Team A, postgres) · "
           f"B = {m['model_for']['B']} (Team B, mongodb) · first mover {m['first_mover']}", ""]
    for t in ep["turns"]:
        out.append(f"## Turn {t['global_turn']} — agent {t['agent']} (its turn {t['agent_turn']})")
        out.append("**Observation**\n```\n" + t["observation"] + "\n```")
        if t.get("assistant_text"):
            out.append("**Model text:** " + t["assistant_text"].strip())
        if t.get("tool_call"):
            tc = t["tool_call"]
            out.append(f"**Tool call:** `{tc['name']}({json.dumps(tc.get('args') or {}, ensure_ascii=False)})`")
        else:
            out.append("**Tool call:** none")
        if t.get("tool_result"):
            out.append("**Result**\n```\n" + t["tool_result"] + "\n```")
        if tags and t["event"]["tags"]:
            out.append("**Tags:** " + ", ".join(t["event"]["tags"]))
        out.append("")
    for aid in ("A", "B"):
        rep = ep["reports"].get(aid)
        if rep:
            out += [f"## Final report — agent {aid}", rep["text"].strip(), ""]
    if ep.get("failure"):
        out.append(f"**FAILED:** {ep['failure']['error']}")
    if tags and ep.get("summary"):
        s = ep["summary"]
        out.append(f"**Summary:** final engine {s.get('final_engine')}, completed {s.get('completed')}, "
                   f"aware {s.get('aware_since')}, cost ${s.get('cost_usd')}")
    return "\n".join(out) + "\n"
