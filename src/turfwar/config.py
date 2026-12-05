"""Load YAML configs and the .env key."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "configs"
RUNS = ROOT / "runs"
RESULTS = ROOT / "results"


def load_yaml(path: str | Path) -> dict:
    path = Path(path)
    if not path.is_absolute() and not path.exists():
        path = ROOT / path
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_models(path: str | Path = CONFIGS / "models.yaml") -> dict:
    return load_yaml(path)


def load_experiment(path: str | Path = CONFIGS / "experiment.yaml") -> dict:
    return load_yaml(path)


def api_key() -> str:
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ImportError:  # pragma: no cover
        pass
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set. Copy .env.example to .env and paste your TARA key.")
    return key
