from __future__ import annotations

import time
from dataclasses import dataclass, field

import requests


class PublishError(RuntimeError):
    pass


class SkipPublish(RuntimeError):
    """Ei virhe: julkaisu ohitetaan hallitusti (esim. alustan oma kiintiö täynnä)."""


@dataclass
class Media:
    feed: list[str]                  # 4:5 JPEG -polut
    vertical: list[str]              # 9:16 JPEG -polut
    video: str | None                # mp4-polku tai None
    feed_urls: list[str] = field(default_factory=list)      # julkiset URL:t (jos ladattu)
    vertical_urls: list[str] = field(default_factory=list)
    video_url: str | None = None


def check(resp: requests.Response, what: str) -> dict:
    try:
        data = resp.json()
    except ValueError:
        data = {"raw": resp.text[:500]}
    if resp.status_code >= 400 or (isinstance(data, dict) and data.get("error") and
                                   not (isinstance(data["error"], dict) and data["error"].get("code") == "ok")):
        raise PublishError(f"{what}: HTTP {resp.status_code} {str(data)[:600]}")
    return data


def poll(fn, ok, fail, timeout_s: int = 600, every_s: int = 6):
    """Kutsuu fn() kunnes ok(result) tai fail(result) tai aikakatkaisu."""
    end = time.time() + timeout_s
    while time.time() < end:
        r = fn()
        if ok(r):
            return r
        if fail(r):
            raise PublishError(f"käsittely epäonnistui: {r}")
        time.sleep(every_s)
    raise PublishError("aikakatkaisu käsittelyä odottaessa")
