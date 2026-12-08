"""Tila ja loki SQLite-tietokannassa: postaukset, julkaisut, tokenit ja tapahtumat."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

from .settings import STATE_DIR

DB_PATH = STATE_DIR / "state.db"
LOG_PATH = STATE_DIR / "events.log"

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
  id TEXT PRIMARY KEY,
  week TEXT NOT NULL,
  scheduled_at TEXT NOT NULL,      -- ISO UTC
  status TEXT NOT NULL,            -- planned | ready | done | rejected | expired
  plan_json TEXT NOT NULL,
  assets_json TEXT,
  copy_json TEXT,
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS publications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id TEXT NOT NULL,
  platform TEXT NOT NULL,
  status TEXT NOT NULL,            -- published | dry_run | failed | skipped
  remote_id TEXT,
  caption TEXT,
  media_hash TEXT,
  error TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pub_platform ON publications(platform, created_at);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def log(event: str, level: str = "info", **data) -> None:
    line = json.dumps({"ts": iso(now_utc()), "level": level, "event": event, **data}, ensure_ascii=False, default=str)
    print(line, flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---------- posts ----------
def upsert_post(post_id: str, week: str, scheduled_at: datetime, status: str, plan: dict) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO posts(id, week, scheduled_at, status, plan_json, created_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(id) DO NOTHING",
            (post_id, week, iso(scheduled_at), status, json.dumps(plan, ensure_ascii=False), iso(now_utc())),
        )


def update_post(post_id: str, **fields) -> None:
    sets, vals = [], []
    for k, v in fields.items():
        if k in ("assets", "copy"):
            k, v = f"{k}_json", json.dumps(v, ensure_ascii=False)
        sets.append(f"{k}=?")
        vals.append(v)
    with _conn() as c:
        c.execute(f"UPDATE posts SET {', '.join(sets)} WHERE id=?", (*vals, post_id))


def _row_to_post(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["plan"] = json.loads(d.pop("plan_json"))
    d["assets"] = json.loads(d.pop("assets_json") or "null")
    d["copy"] = json.loads(d.pop("copy_json") or "null")
    d["scheduled_at"] = datetime.fromisoformat(d["scheduled_at"])
    return d


def posts(status: str | None = None, before: datetime | None = None, week: str | None = None) -> list[dict]:
    q, args = "SELECT * FROM posts WHERE 1=1", []
    if status:
        q += " AND status=?"; args.append(status)
    if before:
        q += " AND scheduled_at<=?"; args.append(iso(before))
    if week:
        q += " AND week=?"; args.append(week)
    q += " ORDER BY scheduled_at"
    with _conn() as c:
        return [_row_to_post(r) for r in c.execute(q, args)]


def week_has_plan(week: str) -> bool:
    with _conn() as c:
        return c.execute("SELECT 1 FROM posts WHERE week=? LIMIT 1", (week,)).fetchone() is not None


# ---------- publications ----------
def record_publication(post_id: str, platform: str, status: str, remote_id: str | None = None,
                       caption: str | None = None, media_hash: str | None = None, error: str | None = None) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO publications(post_id, platform, status, remote_id, caption, media_hash, error, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (post_id, platform, status, remote_id, caption, media_hash, error, iso(now_utc())),
        )


def already_published(post_id: str, platform: str) -> bool:
    with _conn() as c:
        return c.execute(
            "SELECT 1 FROM publications WHERE post_id=? AND platform=? AND status IN ('published','dry_run')",
            (post_id, platform),
        ).fetchone() is not None


def published_since(platform: str, since: datetime) -> list[dict]:
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM publications WHERE platform=? AND status IN ('published','dry_run') AND created_at>=? "
            "ORDER BY created_at DESC", (platform, iso(since)))]


def consecutive_failures(platform: str) -> tuple[int, datetime | None]:
    with _conn() as c:
        rows = c.execute(
            "SELECT status, created_at FROM publications WHERE platform=? AND status IN ('published','failed') "
            "ORDER BY id DESC LIMIT 20", (platform,)).fetchall()
    n, last = 0, None
    for r in rows:
        if r["status"] != "failed":
            break
        n += 1
        last = last or datetime.fromisoformat(r["created_at"])
    return n, last


def is_duplicate(platform: str, caption: str, media_hash: str, window_days: int, threshold: float) -> str | None:
    """Palauttaa syyn, jos sama media tai liian samanlainen teksti on jo julkaistu."""
    since = now_utc() - timedelta(days=window_days)
    norm = " ".join(caption.lower().split())
    for p in published_since(platform, since):
        if p["media_hash"] and p["media_hash"] == media_hash:
            return f"sama kuvasarja julkaistu jo {p['created_at']}"
        old = " ".join((p["caption"] or "").lower().split())
        if old and SequenceMatcher(None, norm, old).ratio() >= threshold:
            return f"liian samanlainen teksti kuin {p['created_at']}"
    return None


def recent_history(days: int = 28) -> list[dict]:
    since = iso(now_utc() - timedelta(days=days))
    with _conn() as c:
        rows = c.execute(
            "SELECT p.plan_json, p.scheduled_at FROM posts p WHERE p.scheduled_at>=? AND p.status IN ('done','ready','planned')",
            (since,)).fetchall()
    out = []
    for r in rows:
        plan = json.loads(r["plan_json"])
        out.append({"date": r["scheduled_at"][:10], "products": plan.get("products"), "format": plan.get("format"),
                    "concept": plan.get("concept")})
    return out


# ---------- kv ----------
def kv_get(key: str, default=None):
    with _conn() as c:
        r = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def kv_set(key: str, value) -> None:
    with _conn() as c:
        c.execute("INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value)))
