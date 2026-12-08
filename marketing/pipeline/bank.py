"""Valmis tekstipankki (content_bank.yaml). Valitsee aina vähiten käytetyn vaihtoehdon,
joten sama teksti toistuu vasta kun kaikki muut on käytetty."""
from __future__ import annotations

import random

import yaml

from . import state
from .settings import ROOT

BANK = yaml.safe_load((ROOT / "content_bank.yaml").read_text(encoding="utf-8"))


def pick(key: str, options: list, rng: random.Random | None = None, commit: bool = True):
    rng = rng or random.Random()
    used = state.kv_get("bank_use", {})
    counts = [used.get(f"{key}:{i}", 0) for i in range(len(options))]
    low = min(counts)
    idx = rng.choice([i for i, c in enumerate(counts) if c == low])
    if commit:
        used[f"{key}:{idx}"] = low + 1
        state.kv_set("bank_use", used)
    return options[idx]


def hook(rng=None):
    return pick("hook", BANK["hooks"], rng)


def cta(rng=None):
    return pick("cta", BANK["ctas"], rng)


def product(slug: str) -> dict:
    return BANK["products"].get(slug, {})


def meme(slug: str, rng=None) -> str:
    return pick(f"{slug}:meme", product(slug).get("meme") or [""], rng)


def caption(slug: str, platform: str, rng=None) -> str:
    if platform == "x" and product(slug).get("x"):
        return pick(f"{slug}:x", product(slug)["x"], rng)
    return pick(f"{slug}:cap", product(slug).get("captions") or [""], rng)


def hashtags(platform: str, rng=None) -> list[str]:
    rng = rng or random.Random()
    h = BANK["hashtags"]
    tags = list(h["core"]) + rng.sample(h["dev"], 3) + rng.sample(h["fashion"], 2)
    return tags
