"""X (Twitter) API v2, OAuth 1.0a -käyttäjäkonteksti.

Tunnukset (.env): X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET
(Access Token & Secret luodaan Developer Portalissa sovellukselle, jonka oikeus on "Read and write".)

Videopostauksissa X saa kuvat (max 4) videon sijaan: kuvat menestyvät X:ssä hyvin
eikä raskasta videon pätkälatausta tarvita.
"""
from __future__ import annotations

from pathlib import Path

from requests_oauthlib import OAuth1Session

from ..settings import env
from .base import Media, PublishError, check

API = "https://api.x.com"


class X:
    name = "x"
    needs_public_urls = False

    def configured(self) -> bool:
        return all(env(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"))

    def _s(self) -> OAuth1Session:
        return OAuth1Session(env("X_API_KEY"), env("X_API_SECRET"), env("X_ACCESS_TOKEN"), env("X_ACCESS_TOKEN_SECRET"))

    def upload_image(self, s: OAuth1Session, path: str) -> str:
        with open(path, "rb") as f:
            r = s.post(f"{API}/2/media/upload", files={"media": (Path(path).name, f, "image/jpeg")},
                       data={"media_category": "tweet_image", "media_type": "image/jpeg"}, timeout=120)
        if r.status_code < 400:
            d = r.json()
            mid = (d.get("data") or {}).get("id") or d.get("media_id_string")
            if mid:
                return str(mid)
        # varalla vanha v1.1-endpoint
        with open(path, "rb") as f:
            r2 = s.post("https://upload.twitter.com/1.1/media/upload.json", files={"media": f}, timeout=120)
        d2 = check(r2, "x media upload")
        if "media_id_string" not in d2:
            raise PublishError(f"x media upload: {r.status_code} {r.text[:300]}")
        return d2["media_id_string"]

    def publish(self, text: str, alt_text: str, media: Media, fmt: str) -> str:
        s = self._s()
        ids = [self.upload_image(s, p) for p in media.feed[:4]]
        body = {"text": text}
        if ids:
            body["media"] = {"media_ids": ids}
        d = check(s.post(f"{API}/2/tweets", json=body, timeout=60), "x tweet")
        return d["data"]["id"]

    def whoami(self) -> dict:
        return check(self._s().get(f"{API}/2/users/me", timeout=30), "x me")
