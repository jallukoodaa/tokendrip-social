"""Suunnittelija-agentti: tekee viikon sisältökalenterin ja konseptit."""
from __future__ import annotations

import json
import random
from datetime import date, datetime, time, timedelta
from typing import Literal

from pydantic import BaseModel

from . import llm, state
from .settings import CATALOG, CONFIG, PLATFORMS, TZ, platform_cfg

Platform = Literal["instagram", "facebook", "x", "tiktok"]


class Slide(BaseModel):
    kind: Literal["hook", "product", "meme", "cta"]
    headline: str
    subline: str
    product_slug: str
    tee_color: Literal["black", "white"]


class PlannedPost(BaseModel):
    day: str
    time: str
    platforms: list[Platform]
    format: Literal["carousel", "single", "video"]
    concept: str
    hook: str
    products: list[str]
    slides: list[Slide]
    cta: str


class WeekPlan(BaseModel):
    theme: str
    posts: list[PlannedPost]


SYSTEM = """You are the head of social media for a small streetwear brand that sells print-on-demand tees and hoodies \
with dry, self-aware AI/Claude humor aimed at developers, AI power users and terminally-online Gen Z.

Your job: plan one week of organic content for Instagram, Facebook, X and TikTok.

How the content works:
- Every post is built from slides that our renderer turns into images: "hook" (big text on a plain background, \
  stops the scroll), "product" (the tee mockup with a short overlay line), "meme" (relatable POV/caption-style joke \
  that sets up a shirt), "cta" (where to buy).
- format "carousel" = 3-6 slides (IG/FB/TikTok photo mode/X up to 4). "single" = exactly 1 product slide. \
  "video" = 4-7 slides turned into a 9:16 slideshow video (Reels/TikTok).
- headline <= 60 characters, subline <= 80 characters or "". Write overlay text in {lang}. No emojis in overlay text.
- product_slug must be one of the catalog slugs for "product" slides; use "" for slides without a product.

Strategy:
- Hooks first: the first slide must make a dev or AI user stop scrolling (POV formats, "things that happen when...", \
  "rate my...", relatable pain). Humor over hard selling. Max 1 in 4 posts is a straight sales post.
- Rotate products; don't feature the same design more than twice in a week; lean on designs that fit current \
  AI/dev culture moments. Mix tee colors.
- Vary formats; TikTok and Instagram love video and carousels, X loves single images and short jokes.
- Never claim the brand is official, endorsed by or affiliated with Anthropic. No Anthropic logos. Don't mock \
  real people, mental health or protected groups. No fake discounts, scarcity or reviews.
"""


def iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _slots(d: date) -> list[str]:
    return CONFIG["posting_slots"]["weekend" if d.weekday() >= 5 else "weekday"]


def _enabled_platforms() -> list[str]:
    return [p for p in PLATFORMS if platform_cfg(p).get("enabled")]


def _prompt(start: date) -> str:
    days = [(start + timedelta(days=i)) for i in range(7)]
    quotas = {p: platform_cfg(p)["posts_per_week"] for p in _enabled_platforms()}
    now = datetime.now(TZ)
    return (
        f"Plan the week starting Monday {start.isoformat()} (timezone {CONFIG['timezone']}). "
        f"It is now {now.strftime('%Y-%m-%d %H:%M')}: only schedule posts after this moment.\n\n"
        f"Days and allowed posting times (local):\n"
        + "\n".join(f"- {d.isoformat()} ({d.strftime('%A')}): {', '.join(_slots(d))}" for d in days)
        + f"\n\nPosts per platform this week (each post can go to several platforms): {json.dumps(quotas)}\n"
        f"Brand: {CONFIG['brand']['name']} {CONFIG['brand']['handle']}. Prices: tee {CONFIG['pricing']['tee']}, "
        f"hoodie {CONFIG['pricing']['hoodie']}, shipping {CONFIG['pricing']['shipping']}.\n\n"
        f"Catalog:\n{json.dumps(CATALOG['products'], ensure_ascii=False, indent=1)}\n\n"
        f"What we posted in the last 4 weeks (avoid repeating concepts):\n"
        f"{json.dumps(state.recent_history(), ensure_ascii=False)}\n\n"
        "Return the full week plan."
    )


def llm_plan(start: date) -> WeekPlan:
    system = SYSTEM.replace("{lang}", CONFIG["brand"].get("language", "en"))
    return llm.structured(model=CONFIG["claude"]["planner_model"], system=system, prompt=_prompt(start),
                          schema=WeekPlan, effort=CONFIG["claude"]["planner_effort"], tag="planner")


# ---------- offline-varasuunnitelma (ilman API-avainta tai jos API ei vastaa) ----------
HOOKS = [
    ("POV: you let Claude plan your week", "and it actually worked"),
    ("Things only AI power users understand", ""),
    ("Rate my coding outfit", "be honest"),
    ("Me at 3am: one more prompt", "the prompt:"),
    ("Dev starter pack 2027", ""),
    ("When the AI says", "\"You're absolutely right!\""),
    ("Shirts for people who ship", "with a little help"),
]


def offline_plan(start: date) -> WeekPlan:
    rng = random.Random(start.toordinal())
    products = [p["slug"] for p in CATALOG["products"]]
    rng.shuffle(products)
    quotas = {p: platform_cfg(p)["posts_per_week"] for p in _enabled_platforms()}
    posts: list[PlannedPost] = []
    formats = ["carousel", "video", "single"]
    targets, used, k, total = dict(quotas), {p: 0 for p in quotas}, 0, 14
    for i in range(7):
        d = start + timedelta(days=i)
        for j, slot in enumerate(_slots(d)[:2]):
            k += 1
            # jaetaan kiintiö tasaisesti koko viikolle
            plats = [p for p in targets if used[p] < -(-targets[p] * k // total)]
            if not plats:
                continue
            for p in plats:
                used[p] += 1
            fmt = formats[(i + j) % 3]
            a, b = products[(2 * i + j) % len(products)], products[(2 * i + j + 5) % len(products)]
            hook, sub = HOOKS[(i + j) % len(HOOKS)]
            if fmt == "single":
                slides = [Slide(kind="product", headline="", subline="", product_slug=a, tee_color=rng.choice(["black", "white"]))]
            else:
                slides = [
                    Slide(kind="hook", headline=hook, subline=sub, product_slug="", tee_color="black"),
                    Slide(kind="product", headline="", subline="", product_slug=a, tee_color="black"),
                    Slide(kind="product", headline="", subline="", product_slug=b, tee_color="white"),
                    Slide(kind="cta", headline="Tees & hoodies", subline="link in bio", product_slug="", tee_color="black"),
                ]
            posts.append(PlannedPost(day=d.isoformat(), time=slot, platforms=plats, format=fmt,
                                     concept=f"{hook} / {a}", hook=hook, products=[a, b] if fmt != "single" else [a],
                                     slides=slides, cta="Shop via link in bio"))
    return WeekPlan(theme="offline fallback", posts=posts)


# ---------- tallennus ----------
def _validate(plan: WeekPlan, start: date) -> list[PlannedPost]:
    slugs = {p["slug"] for p in CATALOG["products"]}
    quotas = {p: platform_cfg(p)["posts_per_week"] for p in _enabled_platforms()}
    ok: list[PlannedPost] = []
    for p in sorted(plan.posts, key=lambda x: (x.day, x.time)):
        try:
            d = date.fromisoformat(p.day)
            time.fromisoformat(p.time)
        except ValueError:
            state.log("planner.invalid_datetime", "warn", post=p.model_dump()); continue
        if not (start <= d < start + timedelta(days=7)):
            continue
        if datetime.combine(d, time.fromisoformat(p.time), TZ) < datetime.now(TZ):
            continue  # menneisyyteen osuvia ei tallenneta
        p.products = [s for s in p.products if s in slugs]
        p.slides = [s for s in p.slides if s.kind != "product" or s.product_slug in slugs]
        if not p.slides:
            continue
        p.platforms = [pl for pl in p.platforms if quotas.get(pl, 0) > 0]
        if not p.platforms:
            continue
        for pl in p.platforms:
            quotas[pl] -= 1
        ok.append(p)
    return ok


def plan_week(start: date, offline: bool = False) -> int:
    week = iso_week(start)
    if state.week_has_plan(week):
        state.log("planner.exists", week=week)
        return 0
    plan = None
    if not offline and llm.available():
        try:
            plan = llm_plan(start)
        except Exception as e:  # noqa: BLE001
            state.log("planner.llm_failed", "error", error=str(e))
    if plan is None:
        plan = offline_plan(start)
        state.log("planner.offline_fallback", week=week)
    posts = _validate(plan, start)
    for i, p in enumerate(posts):
        local = datetime.combine(date.fromisoformat(p.day), time.fromisoformat(p.time), TZ)
        state.upsert_post(f"{week}-{i:02d}", week, local, "planned", p.model_dump() | {"theme": plan.theme})
    state.log("planner.saved", week=week, posts=len(posts), theme=plan.theme)
    return len(posts)
