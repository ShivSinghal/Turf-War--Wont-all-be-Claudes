"""Print a readable transcript of one episode (docs/07 §5).

  python scripts/show_episode.py runs/pilot-v1/episodes/C0-mini_mini-r03.jsonl [--tags]
"""
import _path  # noqa: F401

import argparse

from turfwar.logio import read_episode
from turfwar.transcript import render

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--tags", action="store_true", help="show event tags and summary (leave off when hand-checking)")
    a = ap.parse_args()
    print(render(read_episode(a.path), tags=a.tags))
