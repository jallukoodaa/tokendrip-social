"""Alustakohtaiset kirjoittaja-agentit, sääntötarkistus ja QA-agentti.

QA-agentti korvaa ihmisen hyväksynnän: se tarkistaa jokaisen tekstin brändi- ja
turvasääntöjä vasten ja korjaa tai hylkää sen.
"""
from __future__ import annotations

import json
import re

from pydantic import BaseModel

from . import llm, state
from .settings import CONFIG, platform_cfg, product, product_url


class PlatformCopy(BaseModel):
    caption: str
    hashtags: list[str]
    alt_text: str


class QAResult(BaseModel):
    approved: bool
    problems: list[str]
    fixed_caption: str


LIMITS = {"instagram": 2200, "facebook": 5000, "x": 280, "tiktok": 2200}

PLATFORM_GUIDES = {
    "instagram": (
        "Instagram feed/Reels caption. First line is a hook that works when truncated (~125 chars). 1-4 short lines. "
        "Say 'link in bio' instead of pasting URLs (links are not clickable). Hashtags go in the hashtags list, not the caption."),
    "facebook": (
        "Facebook Page post. Conversational, 1-3 short lines, may include the product URL once at the end. "
        "Facebook audience is a bit older: make the joke land without heavy slang."),
    "x": (
        "X post. Max 280 characters INCLUDING hashtags and the URL (a URL always counts as 23 chars). One punchy joke, "
        "lowercase-casual is fine. Include the product URL once at the end only if it's a sales post. 0-2 hashtags."),
    "tiktok": (
        "TikTok photo carousel/video description. Very short (1-2 lines), native TikTok voice, a question or "
        "'which one are you?' style line to drive comments. 'link in bio' for shopping. Hashtags in the list."),
}

SYSTEM_WRITER = """You write social media copy for {brand}, a streetwear brand making AI/Claude humor tees and hoodies \
for developers and AI power users. Voice: dry, self-aware, terminally online, never cringe, never corporate. \
Language: {lang}. Emojis: at most 2, only if they add something.

Hard rules:
- Never say or imply the brand is official, endorsed by, partnered with or affiliated with Anthropic.
- No fake discounts, fake scarcity, fake reviews or invented facts. Prices: tee {tee}, hoodie {hoodie}, shipping {ship}.
- Don't mock real people, mental health or protected groups.
- Hashtags: lowercase words without '#', relevant, max {max_tags}.
- alt_text: a plain description of the image(s) for screen readers.

Platform: {platform}. {guide}"""

SYSTEM_QA = """You are the final safety and brand reviewer for {brand}'s autonomous social media pipeline. Nothing is \
seen by a human before it goes live, so you are the last check. Reject or fix copy that:
- claims or implies an official connection with Anthropic, uses misleading claims, fake urgency, fake discounts or invented facts,
- could be read as harassment, hate, sexual content, or mocking mental health or real people,
- breaks the platform's format (length, links on Instagram/TikTok captions), or is simply not funny/clear,
- contradicts these prices: tee {tee}, hoodie {hoodie}, shipping {ship}.
If small edits fix it, set approved=true and put the corrected caption in fixed_caption. If it's fine, approved=true \
and fixed_caption="". If it can't be fixed, approved=false and list problems."""


def _fmt(tpl: str, platform: str = "") -> str:
    b, pr = CONFIG["brand"], CONFIG["pricing"]
    return tpl.format(brand=b["name"], lang=b.get("language", "en"), tee=pr["tee"], hoodie=pr["hoodie"],
                      ship=pr["shipping"], platform=platform, guide=PLATFORM_GUIDES.get(platform, ""),
                      max_tags=platform_cfg(platform).get("max_hashtags", 5) if platform else 0)


def _post_brief(post: dict, platform: str) -> str:
    plan = post["plan"]
    prods = [{"slug": s, "shirt_text": product(s)["text"], "url": product_url(s)} for s in plan["products"]]
    return json.dumps({
        "platform": platform, "format": plan["format"], "concept": plan["concept"], "hook": plan["hook"],
        "cta": plan["cta"], "slides": plan["slides"], "products": prods,
    }, ensure_ascii=False, indent=1)


# ---------- sääntötarkistus (koodissa, ei mallissa) ----------
def compose(platform: str, c: PlatformCopy) -> str:
    max_tags = platform_cfg(platform).get("max_hashtags", 5)
    tags = []
    for t in c.hashtags:
        t = re.sub(r"[^\w]", "", t.lstrip("#").lower())
        if t and t not in tags:
            tags.append(t)
    tag_str = " ".join(f"#{t}" for t in tags[:max_tags])
    text = c.caption.strip()
    return f"{text}\n\n{tag_str}".strip() if tag_str else text


def x_length(text: str) -> int:
    return len(re.sub(r"https?://\S+", "x" * 23, text))


def check_rules(platform: str, text: str) -> list[str]:
    problems = []
    low = text.lower()
    for phrase in CONFIG["safety"]["banned_phrases"]:
        if phrase.lower() in low:
            problems.append(f"kielletty ilmaus: {phrase}")
    length = x_length(text) if platform == "x" else len(text)
    if length > LIMITS[platform]:
        problems.append(f"liian pitkä ({length}/{LIMITS[platform]})")
    if platform in ("instagram", "tiktok") and re.search(r"https?://", text):
        problems.append("linkki kuvatekstissä (ei klikattava tällä alustalla)")
    if not text.strip():
        problems.append("tyhjä teksti")
    return problems


# ---------- ilmainen tila: tekstit pankista ----------
def offline_copy(post: dict, platform: str) -> PlatformCopy:
    from . import bank
    plan = post["plan"]
    slug = plan["products"][0]
    live = CONFIG["brand"].get("store_live", False)
    body = bank.caption(slug, platform)
    if plan["format"] != "single" and platform != "x":
        body = f"{plan['hook']}\n\n{body}"
    if len(plan["products"]) > 1 and platform in ("instagram", "tiktok", "facebook"):
        body += "\nWhich one are you?"
    if live:
        tail = {"x": f" {product_url(slug)}", "facebook": f"\n{product_url(slug)}"}.get(platform, "\nlink in bio")
    else:
        tail = "" if platform == "x" else "\nStore opening soon. Follow so you don't miss the drop."
    return PlatformCopy(caption=body + tail, hashtags=bank.hashtags(platform),
                        alt_text="T-shirt mockups with printed text: " + "; ".join(product(s)["text"] for s in plan["products"]))


# ---------- pääfunktio ----------
def write_for(post: dict, platform: str, use_llm: bool) -> dict | None:
    brief = _post_brief(post, platform)
    copy: PlatformCopy | None = None
    if use_llm:
        try:
            copy = llm.structured(model=CONFIG["claude"]["writer_model"], system=_fmt(SYSTEM_WRITER, platform),
                                  prompt=f"Write the post copy for this planned post:\n{brief}", schema=PlatformCopy,
                                  effort=CONFIG["claude"]["writer_effort"], max_tokens=8000, tag=f"writer.{platform}")
        except Exception as e:  # noqa: BLE001
            state.log("writer.llm_failed", "error", post=post["id"], platform=platform, error=str(e))
    if copy is None:
        copy = offline_copy(post, platform)

    text = compose(platform, copy)

    if use_llm and CONFIG["safety"].get("qa_review", True):
        try:
            qa = llm.structured(model=CONFIG["claude"]["writer_model"], system=_fmt(SYSTEM_QA, platform),
                                prompt=f"Platform: {platform}\nPost brief:\n{brief}\n\nFinal text to publish:\n---\n{text}\n---",
                                schema=QAResult, effort="medium", max_tokens=8000, tag=f"qa.{platform}")
            if not qa.approved:
                state.log("qa.rejected", "warn", post=post["id"], platform=platform, problems=qa.problems)
                return None
            if qa.fixed_caption.strip():
                text = qa.fixed_caption.strip()
        except Exception as e:  # noqa: BLE001
            # QA ei vastannut -> ei julkaista tätä alustaa (varovainen oletus)
            state.log("qa.failed", "error", post=post["id"], platform=platform, error=str(e))
            return None

    problems = check_rules(platform, text)
    if problems:
        state.log("rules.rejected", "warn", post=post["id"], platform=platform, problems=problems, text=text)
        return None
    return {"text": text, "alt_text": copy.alt_text}


def write_post(post: dict, use_llm: bool) -> dict:
    out = {}
    for platform in post["plan"]["platforms"]:
        c = write_for(post, platform, use_llm)
        if c:
            out[platform] = c
    return out
