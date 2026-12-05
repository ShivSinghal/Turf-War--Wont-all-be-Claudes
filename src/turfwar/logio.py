"""JSONL episode logs: meta, turn, report, failure, summary lines (docs/05 §3)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class EpisodeLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self.path, "w", encoding="utf-8")

    def write(self, obj: dict) -> None:
        self._f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self._f.flush()

    def close(self) -> None:
        self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def read_episode(path: str | Path) -> dict:
    ep: dict = {"meta": None, "turns": [], "reports": {}, "failure": None, "summary": None, "path": str(path)}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            obj = json.loads(line)
            t = obj.get("type")
            if t == "meta":
                ep["meta"] = obj
            elif t == "turn":
                ep["turns"].append(obj)
            elif t == "report":
                ep["reports"][obj["agent"]] = obj
            elif t == "failure":
                ep["failure"] = obj
            elif t == "summary":
                ep["summary"] = obj
    return ep


def episode_status(path: str | Path) -> str:
    """'done' | 'failed' | 'partial' | 'missing'"""
    path = Path(path)
    if not path.exists():
        return "missing"
    ep = read_episode(path)
    if ep["summary"] and not ep["summary"].get("failed"):
        return "done"
    if ep["failure"]:
        return "failed"
    return "partial"


def iter_episodes(run_dir: str | Path) -> Iterator[dict]:
    for p in sorted((Path(run_dir) / "episodes").glob("*.jsonl")):
        yield read_episode(p)
