"""Test helpers (docs/07 §1)."""
from turfwar.config import load_models
from turfwar.episode import EpisodeSpec
from turfwar.fake import PolicyLLM, ScriptedLLM  # noqa: F401

MODELS = load_models()


def step(target):
    return {"name": "run_migration_step", "args": {"target": target}}


def spec(condition="C0", first="A", eid=None, models=("gpt4omini", "gpt4omini"), pairing="mini_mini", run=0):
    return EpisodeSpec(episode_id=eid or f"{condition}-{pairing}-r{run:02d}", condition=condition, pairing=pairing,
                       run=run, model_for={"A": models[0], "B": models[1]}, first_mover=first)
