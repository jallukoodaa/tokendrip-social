"""Orkestrointi: suunnittele -> rakenna (kuvat + tekstit) -> julkaise turvatarkistuksin.

`tick()` ajetaan esim. 30 min välein. Se on idempotentti: voi ajaa kuinka usein tahansa.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import assets, llm, planner, state, storage, writers
from .publishers import PUBLISHERS
from .publishers.base import Media, SkipPublish
from .settings import CONFIG, DRY_RUN, TZ, paused, platform_cfg

SAFETY = CONFIG["safety"]


# ---------- suunnittelu ----------
def ensure_plans(offline: bool = False) -> None:
    today = datetime.now(TZ).date()
    this_week = planner.week_start(today)
    planner.plan_week(this_week, offline)
    if today.weekday() >= 5:  # viikonloppuna suunnitellaan jo seuraava viikko
        planner.plan_week(this_week + timedelta(days=7), offline)


# ---------- rakentaminen ----------
def build_due(offline: bool = False) -> None:
    horizon = state.now_utc() + timedelta(hours=SAFETY["build_ahead_hours"])
    use_llm = llm.available() and not offline
    for post in state.posts(status="planned", before=horizon):
        try:
            a = assets.render_post(post)
            copy = writers.write_post(post, use_llm)
            if not copy:
                state.update_post(post["id"], status="rejected", note="yksikään alusta ei läpäissyt tarkistuksia",
                                  assets=a)
                state.log("build.rejected", "warn", post=post["id"])
                continue
            state.update_post(post["id"], status="ready", assets=a, copy=copy)
            state.log("build.ready", post=post["id"], platforms=list(copy))
        except Exception as e:  # noqa: BLE001
            state.log("build.failed", "error", post=post["id"], error=repr(e))


# ---------- julkaisu ----------
def _platform_blocked(platform: str) -> str | None:
    cfg = platform_cfg(platform)
    if not cfg.get("enabled"):
        return "pois päältä (config)"
    pub = PUBLISHERS[platform]
    if DRY_RUN:
        return None  # kuivaharjoittelussa simuloidaan kaikki alustat
    if not pub.configured():
        return "tunnukset puuttuvat (.env)"
    if pub.needs_public_urls and not storage.configured() and not DRY_RUN:
        return "mediasäilö puuttuu (MEDIA_S3_*)"
    n, last = state.consecutive_failures(platform)
    if n >= SAFETY["max_consecutive_failures"] and last and \
            state.now_utc() - last < timedelta(hours=SAFETY["failure_pause_hours"]):
        return f"tauolla {n} peräkkäisen virheen takia"
    return None


def _rate_limited(platform: str) -> str | None:
    cfg = platform_cfg(platform)
    local_midnight = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    today = state.published_since(platform, local_midnight)
    if len(today) >= cfg.get("max_per_day", 2):
        return "päiväkiintiö täynnä"
    recent = state.published_since(platform, state.now_utc() - timedelta(minutes=cfg.get("min_gap_minutes", 120)))
    if recent:
        return "liian pian edellisestä"
    return None


def _failures_for(post_id: str, platform: str) -> int:
    with state._conn() as c:  # noqa: SLF001
        return c.execute("SELECT COUNT(*) FROM publications WHERE post_id=? AND platform=? AND status='failed'",
                         (post_id, platform)).fetchone()[0]


def _terminal(post_id: str, platform: str) -> bool:
    with state._conn() as c:  # noqa: SLF001
        r = c.execute("SELECT 1 FROM publications WHERE post_id=? AND platform=? AND status IN "
                      "('published','dry_run','skipped')", (post_id, platform)).fetchone()
    return bool(r) or _failures_for(post_id, platform) >= 2


def publish_due() -> None:
    if paused():
        state.log("publish.paused", "warn")
        return
    now = state.now_utc()
    grace = timedelta(minutes=SAFETY["publish_late_grace_minutes"])
    for post in state.posts(status="ready", before=now):
        a, copy = post["assets"], post["copy"]
        media = Media(feed=a["feed"], vertical=a["vertical"], video=a["video"])
        uploaded = False
        late = now - post["scheduled_at"] > grace
        for platform, c in copy.items():
            if _terminal(post["id"], platform):
                continue
            if late:
                state.record_publication(post["id"], platform, "skipped", error="myöhästyi")
                continue
            blocked = _platform_blocked(platform)
            if blocked:
                state.log("publish.blocked", platform=platform, post=post["id"], reason=blocked)
                if "tunnukset" in blocked or "pois päältä" in blocked:
                    state.record_publication(post["id"], platform, "skipped", error=blocked)
                continue  # tilapäinen este -> yritetään seuraavalla ajolla
            limited = _rate_limited(platform)
            if limited:
                state.log("publish.deferred", platform=platform, post=post["id"], reason=limited)
                continue
            dup = state.is_duplicate(platform, c["text"], a["media_hash"], SAFETY["duplicate_window_days"],
                                     SAFETY["caption_similarity_threshold"])
            if dup:
                state.record_publication(post["id"], platform, "skipped", error=f"duplikaatti: {dup}")
                state.log("publish.duplicate", "warn", platform=platform, post=post["id"], reason=dup)
                continue
            if DRY_RUN:
                state.record_publication(post["id"], platform, "dry_run", caption=c["text"], media_hash=a["media_hash"])
                state.log("publish.dry_run", platform=platform, post=post["id"], text=c["text"])
                continue
            pub = PUBLISHERS[platform]
            try:
                if pub.needs_public_urls and not uploaded:
                    prefix = f"posts/{post['id']}"
                    media.feed_urls = storage.upload_many(media.feed, prefix)
                    media.vertical_urls = storage.upload_many(media.vertical, prefix)
                    media.video_url = storage.upload(media.video, f"{prefix}/video.mp4") if media.video else None
                    uploaded = True
                remote_id = pub.publish(c["text"], c.get("alt_text", ""), media, post["plan"]["format"])
                state.record_publication(post["id"], platform, "published", remote_id=remote_id,
                                         caption=c["text"], media_hash=a["media_hash"])
                state.log("publish.ok", platform=platform, post=post["id"], remote_id=remote_id)
            except SkipPublish as e:
                state.log("publish.deferred", platform=platform, post=post["id"], reason=str(e))
            except Exception as e:  # noqa: BLE001
                state.record_publication(post["id"], platform, "failed", error=repr(e)[:1000])
                state.log("publish.failed", "error", platform=platform, post=post["id"], error=repr(e)[:1000])
        if all(_terminal(post["id"], p) for p in copy):
            state.update_post(post["id"], status="done")


def expire_stale() -> None:
    """Planned-postaukset, joita ei saatu rakennettua ajoissa, merkitään vanhentuneiksi."""
    cutoff = state.now_utc() - timedelta(minutes=SAFETY["publish_late_grace_minutes"])
    for post in state.posts(status="planned", before=cutoff):
        state.update_post(post["id"], status="expired")


def tick(offline: bool = False) -> None:
    state.log("tick.start", dry_run=DRY_RUN, llm=llm.available() and not offline)
    ensure_plans(offline)
    expire_stale()
    build_due(offline)
    publish_due()
    state.log("tick.end")
