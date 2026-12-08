"""TikTok Content Posting API.

Tunnukset (.env): TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET, TIKTOK_REDIRECT_URI
Kertakirjautuminen: python run.py tiktok-auth  -> avaa linkki, kopioi ?code=... ->
                    python run.py tiktok-auth --code <code>
Tokenit tallentuvat tilaan ja päivittyvät automaattisesti.

Tilat (config.yaml platforms.tiktok.mode):
  inbox  = sisältö menee TikTok-sovelluksen postilaatikkoon luonnoksena (toimii heti,
           julkaisu yhdellä napautuksella sovelluksessa, jolloin voi lisätä trendimusiikin)
  direct = suora julkaisu. Ennen kuin TikTok on auditoinut sovelluksen, suorat julkaisut
           näkyvät vain tilille itselleen (SELF_ONLY). Aseta TIKTOK_AUDITED=1 auditoinnin jälkeen.
Lähetystapa:
  oletus           = video ladataan tiedostona suoraan TikTokiin (ei vaadi omaa domainia).
                     Kuvakarusellit lähetetään 9:16-videona.
  TIKTOK_PULL_FROM_URL=1 = TikTok hakee median julkisesta URL:sta; mahdollistaa kuvakarusellit,
                     mutta mediadomain pitää vahvistaa TikTok-sovelluksen URL properties -kohdassa.
"""
from __future__ import annotations

import secrets
import time
from urllib.parse import urlencode

import requests

from .. import state
from ..settings import env, platform_cfg
from .base import Media, PublishError, check, poll

API = "https://open.tiktokapis.com"
SCOPES = "user.info.basic,video.publish,video.upload"


def auth_url() -> str:
    q = {"client_key": env("TIKTOK_CLIENT_KEY"), "scope": SCOPES, "response_type": "code",
         "redirect_uri": env("TIKTOK_REDIRECT_URI"), "state": secrets.token_urlsafe(8)}
    return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode(q)


def _save_tokens(d: dict) -> None:
    state.kv_set("tiktok_tokens", {
        "access_token": d["access_token"], "refresh_token": d["refresh_token"],
        "expires_at": time.time() + int(d.get("expires_in", 86400)) - 300, "open_id": d.get("open_id"),
    })


def exchange_code(code: str) -> dict:
    d = check(requests.post(f"{API}/v2/oauth/token/", data={
        "client_key": env("TIKTOK_CLIENT_KEY"), "client_secret": env("TIKTOK_CLIENT_SECRET"),
        "code": code, "grant_type": "authorization_code", "redirect_uri": env("TIKTOK_REDIRECT_URI"),
    }, timeout=30), "tiktok token")
    _save_tokens(d)
    return d


def access_token() -> str:
    t = state.kv_get("tiktok_tokens")
    if not t:
        if env("TIKTOK_REFRESH_TOKEN"):
            t = {"refresh_token": env("TIKTOK_REFRESH_TOKEN"), "expires_at": 0}
        else:
            raise PublishError("TikTok ei ole kirjautunut: aja python run.py tiktok-auth")
    if time.time() >= t.get("expires_at", 0):
        d = check(requests.post(f"{API}/v2/oauth/token/", data={
            "client_key": env("TIKTOK_CLIENT_KEY"), "client_secret": env("TIKTOK_CLIENT_SECRET"),
            "grant_type": "refresh_token", "refresh_token": t["refresh_token"],
        }, timeout=30), "tiktok refresh")
        _save_tokens(d)
        return d["access_token"]
    return t["access_token"]


class TikTok:
    name = "tiktok"

    @property
    def needs_public_urls(self) -> bool:
        return env("TIKTOK_PULL_FROM_URL", "0") == "1"

    def _upload_file_init(self, url: str, body: dict, path: str) -> dict:
        import os
        size = os.path.getsize(path)
        body = {**body, "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size,
                                        "total_chunk_count": 1}}
        d = check(requests.post(url, headers=self._h(), json=body, timeout=60), "tiktok init")
        with open(path, "rb") as f:
            r = requests.put(d["data"]["upload_url"], data=f.read(), timeout=300, headers={
                "Content-Type": "video/mp4", "Content-Length": str(size),
                "Content-Range": f"bytes 0-{size - 1}/{size}"})
        if r.status_code >= 400:
            raise PublishError(f"tiktok upload: HTTP {r.status_code} {r.text[:300]}")
        return d

    def configured(self) -> bool:
        return bool(env("TIKTOK_CLIENT_KEY") and env("TIKTOK_CLIENT_SECRET") and
                    (state.kv_get("tiktok_tokens") or env("TIKTOK_REFRESH_TOKEN")))

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {access_token()}", "Content-Type": "application/json; charset=UTF-8"}

    def _privacy(self) -> str:
        if env("TIKTOK_AUDITED", "0") != "1":
            return "SELF_ONLY"
        d = check(requests.post(f"{API}/v2/post/publish/creator_info/query/", headers=self._h(), timeout=30),
                  "tiktok creator_info")
        opts = (d.get("data") or {}).get("privacy_level_options", [])
        return "PUBLIC_TO_EVERYONE" if "PUBLIC_TO_EVERYONE" in opts else (opts[0] if opts else "SELF_ONLY")

    def publish(self, text: str, alt_text: str, media: Media, fmt: str) -> str:
        mode = platform_cfg("tiktok").get("mode", "inbox")
        direct = mode == "direct"
        title = text.split("\n")[0][:90]
        if not self.needs_public_urls:
            if not media.video:
                raise PublishError("TikTok tarvitsee videon (ei mediadomainia)")
            if direct:
                body = {"post_info": {"title": text[:2200], "privacy_level": self._privacy(),
                                      "disable_comment": False, "disable_duet": False, "disable_stitch": False}}
                url = f"{API}/v2/post/publish/video/init/"
            else:
                body, url = {}, f"{API}/v2/post/publish/inbox/video/init/"
            d = self._upload_file_init(url, body, media.video)
        elif fmt == "video" and media.video_url:
            if direct:
                body = {"post_info": {"title": text[:2200], "privacy_level": self._privacy(),
                                      "disable_comment": False, "disable_duet": False, "disable_stitch": False},
                        "source_info": {"source": "PULL_FROM_URL", "video_url": media.video_url}}
                url = f"{API}/v2/post/publish/video/init/"
            else:
                body = {"source_info": {"source": "PULL_FROM_URL", "video_url": media.video_url}}
                url = f"{API}/v2/post/publish/inbox/video/init/"
        else:
            if not media.vertical_urls:
                raise PublishError("ei julkisia kuva-URL:eja")
            post_info = {"title": title, "description": text[:4000], "auto_add_music": True}
            if direct:
                post_info |= {"privacy_level": self._privacy(), "disable_comment": False}
            body = {"post_info": post_info,
                    "source_info": {"source": "PULL_FROM_URL", "photo_cover_index": 0,
                                    "photo_images": media.vertical_urls[:35]},
                    "post_mode": "DIRECT_POST" if direct else "MEDIA_UPLOAD", "media_type": "PHOTO"}
            url = f"{API}/v2/post/publish/content/init/"
        if self.needs_public_urls:
            d = check(requests.post(url, headers=self._h(), json=body, timeout=60), "tiktok init")
        publish_id = d["data"]["publish_id"]
        poll(lambda: check(requests.post(f"{API}/v2/post/publish/status/fetch/", headers=self._h(),
                                         json={"publish_id": publish_id}, timeout=30), "tiktok status")["data"],
             ok=lambda r: r.get("status") in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"),
             fail=lambda r: r.get("status") == "FAILED", timeout_s=900, every_s=10)
        return publish_id

    def whoami(self) -> dict:
        return check(requests.get(f"{API}/v2/user/info/?fields=open_id,display_name", headers=self._h(), timeout=30),
                     "tiktok user")
