"""Asetukset: config.yaml + catalog.yaml + .env."""
from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def env(key: str, default: str | None = None) -> str | None:
    val = os.getenv(key)
    return val if val not in (None, "") else default


def _load(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


CONFIG = _load("config.yaml")
CATALOG = _load("catalog.yaml")

TZ = ZoneInfo(CONFIG.get("timezone", "Europe/Helsinki"))
DRY_RUN = env("DRY_RUN", "1") == "1"
STATE_DIR = Path(env("STATE_DIR", str(ROOT / "state")))
OUTPUT_DIR = Path(env("OUTPUT_DIR", str(ROOT / "output")))
DESIGNS_DIR = Path(env("DESIGNS_DIR", str((ROOT / CONFIG["designs_dir"]).resolve())))
FONTS_DIR = ROOT / "fonts"
MUSIC_DIR = ROOT / "assets" / "music"
PAUSE_FILE = ROOT / "PAUSE"

STATE_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

PLATFORMS = ["instagram", "facebook", "x", "tiktok"]


def platform_cfg(name: str) -> dict:
    return CONFIG["platforms"].get(name, {})


def product(slug: str) -> dict:
    for p in CATALOG["products"]:
        if p["slug"] == slug:
            return p
    raise KeyError(f"Tuntematon tuote: {slug}")


def product_url(slug: str) -> str:
    p = product(slug)
    if p.get("url"):
        return p["url"]
    b = CONFIG["brand"]
    return b["product_url_template"].format(store_url=b["store_url"].rstrip("/"), slug=slug)


def paused() -> bool:
    return PAUSE_FILE.exists() or env("PAUSE", "0") == "1"
