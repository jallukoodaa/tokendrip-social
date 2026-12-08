"""Instagram (Graph API, Content Publishing) ja Facebook-sivu.

Instagram toimii kahdella tavalla:
  A) Instagram Login (EI vaadi Facebook-sivua; Creator- tai Business-tili):
     IG_ACCESS_TOKEN  pitkäikäinen token sovelluksen "Generate token" -napista (60 pv).
                      Putki uusii sen automaattisesti 7 päivän välein, joten se ei vanhene.
     IG_USER_ID       (valinnainen) haetaan automaattisesti /me-kutsulla.
  B) Facebook Login (vaatii Facebook-sivun), tunnukset alla.

Tunnukset (.env):
  META_ACCESS_TOKEN   System User -token (ei vanhene), oikeudet: instagram_basic,
                      instagram_content_publish, pages_manage_posts, pages_read_engagement,
                      pages_show_list, business_management
  META_PAGE_ID        Facebook-sivun ID
  META_PAGE_TOKEN     (valinnainen) sivun token; jos puuttuu, haetaan automaattisesti
  IG_USER_ID          Instagram-yritystilin ID (haetaan komennolla: python run.py check)
"""
from __future__ import annotations

import json
from pathlib import Path

import requests

from ..settings import env
from .base import Media, PublishError, SkipPublish, check, poll

TIMEOUT = 120


def graph() -> str:
    return f"https://graph.facebook.com/{env('META_GRAPH_VERSION', 'v23.0')}"


def _get(path: str, token: str, **params) -> dict:
    return check(requests.get(f"{graph()}/{path}", params={**params, "access_token": token}, timeout=TIMEOUT), path)


def _post(path: str, token: str, files=None, **data) -> dict:
    return check(requests.post(f"{graph()}/{path}", data={**data, "access_token": token}, files=files,
                               timeout=TIMEOUT * 5 if files else TIMEOUT), path)


# ---------------- Instagram Login -token (ei FB-sivua) ----------------
IG_GRAPH = "https://graph.instagram.com"
REFRESH_EVERY_S = 7 * 86400


def ig_login_token() -> str | None:
    """Palauttaa voimassa olevan Instagram Login -tokenin ja uusii sen tarvittaessa."""
    import time

    from .. import state
    saved = state.kv_get("ig_token")
    seed = env("IG_ACCESS_TOKEN")
    if not saved and not seed:
        return None
    if not saved or (seed and saved.get("seed") != seed[-12:]):
        saved = {"token": seed, "seed": seed[-12:], "refreshed_at": 0}  # uusi token salaisuuksissa -> käytä sitä
    if time.time() - saved["refreshed_at"] > REFRESH_EVERY_S:
        try:
            r = check(requests.get(f"{IG_GRAPH}/refresh_access_token",
                                   params={"grant_type": "ig_refresh_token", "access_token": saved["token"]},
                                   timeout=TIMEOUT), "ig refresh")
            saved = {**saved, "token": r["access_token"], "refreshed_at": time.time()}
            state.log("ig.token_refreshed", expires_in=r.get("expires_in"))
        except PublishError as e:
            state.log("ig.token_refresh_failed", "warn", error=str(e)[:300])
        state.kv_set("ig_token", saved)
    return saved["token"]


# ---------------- Instagram ----------------
class Instagram:
    name = "instagram"
    needs_public_urls = True

    def _login_mode(self) -> bool:
        return bool(env("IG_ACCESS_TOKEN"))

    def _base(self) -> str:
        return f"{IG_GRAPH}/{env('META_GRAPH_VERSION', 'v23.0')}" if self._login_mode() else graph()

    def _auth(self) -> tuple[str, str]:
        if self._login_mode():
            token = ig_login_token()
            ig = env("IG_USER_ID")
            if not ig:
                from .. import state
                ig = state.kv_get("ig_user_id")
                if not ig:
                    ig = check(requests.get(f"{self._base()}/me", params={"fields": "user_id,username",
                               "access_token": token}, timeout=TIMEOUT), "ig me")["user_id"]
                    state.kv_set("ig_user_id", ig)
            return token, str(ig)
        return env("META_ACCESS_TOKEN"), env("IG_USER_ID")

    def configured(self) -> bool:
        return self._login_mode() or bool(env("META_ACCESS_TOKEN") and env("IG_USER_ID"))

    def _get(self, path, token, **params):
        return check(requests.get(f"{self._base()}/{path}", params={**params, "access_token": token},
                                  timeout=TIMEOUT), path)

    def _post(self, path, token, **data):
        return check(requests.post(f"{self._base()}/{path}", data={**data, "access_token": token},
                                   timeout=TIMEOUT), path)

    def _wait(self, container_id: str, token: str) -> None:
        poll(lambda: self._get(container_id, token, fields="status_code,status"),
             ok=lambda r: r.get("status_code") == "FINISHED",
             fail=lambda r: r.get("status_code") in ("ERROR", "EXPIRED"), timeout_s=900, every_s=8)

    def publish(self, text: str, alt_text: str, media: Media, fmt: str) -> str:
        token, ig = self._auth()
        limit = self._get(f"{ig}/content_publishing_limit", token, fields="quota_usage,config").get("data", [{}])[0]
        total = (limit.get("config") or {}).get("quota_total", 100)
        if limit.get("quota_usage", 0) >= total:
            raise SkipPublish(f"Instagramin 24 h julkaisukiintiö täynnä ({total})")

        if fmt == "video" and media.video_url:
            cid = self._post(f"{ig}/media", token, media_type="REELS", video_url=media.video_url, caption=text,
                        share_to_feed="true")["id"]
        elif len(media.feed_urls) >= 2:
            children = [
                self._post(f"{ig}/media", token, image_url=u, is_carousel_item="true")["id"]
                for u in media.feed_urls[:10]
            ]
            for c in children:
                self._wait(c, token)
            cid = self._post(f"{ig}/media", token, media_type="CAROUSEL", children=",".join(children), caption=text)["id"]
        elif media.feed_urls:
            cid = self._post(f"{ig}/media", token, image_url=media.feed_urls[0], caption=text, alt_text=alt_text[:1000])["id"]
        else:
            raise PublishError("ei julkisia media-URL:eja")
        self._wait(cid, token)
        return self._post(f"{ig}/media_publish", token, creation_id=cid)["id"]

    def whoami(self) -> dict:
        token, ig = self._auth()
        return self._get(ig, token, fields="id,username,followers_count")


# ---------------- Facebook-sivu ----------------
class Facebook:
    name = "facebook"
    needs_public_urls = False  # tiedostot ladataan suoraan

    def configured(self) -> bool:
        return bool(env("META_ACCESS_TOKEN") and env("META_PAGE_ID"))

    def page_token(self) -> str:
        if env("META_PAGE_TOKEN"):
            return env("META_PAGE_TOKEN")
        data = _get(env("META_PAGE_ID"), env("META_ACCESS_TOKEN"), fields="access_token")
        if "access_token" not in data:
            raise PublishError("sivun tokenia ei saatu; tarkista että System Userilla on sivu-oikeus")
        return data["access_token"]

    def publish(self, text: str, alt_text: str, media: Media, fmt: str) -> str:
        page, token = env("META_PAGE_ID"), self.page_token()
        if fmt == "video" and media.video:
            with open(media.video, "rb") as f:
                return _post(f"{page}/videos", token, files={"source": (Path(media.video).name, f, "video/mp4")},
                             description=text)["id"]
        if len(media.feed) == 1:
            with open(media.feed[0], "rb") as f:
                return _post(f"{page}/photos", token, files={"source": f}, message=text, alt_text_custom=alt_text[:1000])["id"]
        ids = []
        for p in media.feed[:10]:
            with open(p, "rb") as f:
                ids.append(_post(f"{page}/photos", token, files={"source": f}, published="false")["id"])
        data = {f"attached_media[{i}]": json.dumps({"media_fbid": mid}) for i, mid in enumerate(ids)}
        return _post(f"{page}/feed", token, message=text, **data)["id"]

    def whoami(self) -> dict:
        return _get(env("META_PAGE_ID"), self.page_token(), fields="id,name,instagram_business_account")
