"""Kuvat ja videot: paitamockupit, tekstipäällys, karusellit ja 9:16-slideshow-videot.

Mockupit piirretään Pillowilla suoraan designien painotiedostoista, joten putki toimii
heti. Kun Printful-tuotteet ovat valmiina, voit lisätä oikeat Printful-mockupit
kansioon assets/mockups/<slug>_<color>.png, niin niitä käytetään piirrettyjen sijaan.
"""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .settings import CONFIG, DESIGNS_DIR, FONTS_DIR, MUSIC_DIR, OUTPUT_DIR, ROOT

FEED = (1080, 1350)      # IG/FB/X 4:5
VERTICAL = (1080, 1920)  # TikTok/Reels 9:16
MOCKUPS_DIR = ROOT / "assets" / "mockups"

TEE_POLY = [(330, 70), (200, 108), (55, 262), (150, 352), (232, 292), (236, 945),
            (764, 945), (768, 292), (850, 352), (945, 262), (800, 108), (670, 70)]


def hexrgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


C = {k: hexrgb(v) for k, v in CONFIG["brand"]["colors"].items()}


@lru_cache(maxsize=16)
def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    files = {"black": "Inter-ExtraBold.otf", "bold": "Inter-Bold.otf", "semi": "Inter-SemiBold.otf",
             "mono": "JetBrainsMono-Bold.ttf"}
    return ImageFont.truetype(str(FONTS_DIR / files[weight]), size)


# ---------- teksti ----------
def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            test = f"{cur} {word}".strip()
            if draw.textlength(test, font=f) <= max_w or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def fit_text(draw, text, weight, max_w, max_h, start, min_size=28, spacing=1.12):
    size = start
    while size >= min_size:
        f = font(weight, size)
        lines = wrap(draw, text, f, max_w)
        h = int(len(lines) * size * spacing)
        if h <= max_h and all(draw.textlength(l, font=f) <= max_w for l in lines):
            return f, lines, h
        size -= 4
    f = font(weight, min_size)
    lines = wrap(draw, text, f, max_w)
    return f, lines, int(len(lines) * min_size * spacing)


def draw_block(draw, text, weight, box, color, start, align="center", spacing=1.12):
    x0, y0, x1, y1 = box
    f, lines, h = fit_text(draw, text, weight, x1 - x0, y1 - y0, start, spacing=spacing)
    y = y0 + ((y1 - y0) - h) // 2
    for line in lines:
        w = draw.textlength(line, font=f)
        x = x0 + ((x1 - x0) - w) // 2 if align == "center" else x0
        draw.text((x, y), line, font=f, fill=color)
        y += int(f.size * spacing)
    return h


# ---------- mockup ----------
def load_design(slug: str, tee_color: str) -> Image.Image:
    path = DESIGNS_DIR / slug / f"{slug}_{tee_color}-tee.png"
    im = Image.open(path).convert("RGBA")
    bbox = im.getchannel("A").getbbox()
    return im.crop(bbox) if bbox else im


def tee_mockup(slug: str, tee_color: str, width: int) -> Image.Image:
    custom = MOCKUPS_DIR / f"{slug}_{tee_color}.png"
    if custom.exists():
        im = Image.open(custom).convert("RGBA")
        return im.resize((width, int(im.height * width / im.width)), Image.LANCZOS)

    S = 2  # piirretään 2x ja skaalataan alas (pehmeät reunat)
    W = width * S
    k = W / 1000
    mask = Image.new("L", (W, W), 0)
    md = ImageDraw.Draw(mask)
    md.polygon([(x * k, y * k) for x, y in TEE_POLY], fill=255)
    md.ellipse([405 * k, 30 * k, 595 * k, 135 * k], fill=0)  # kaula-aukko

    base = (24, 24, 24) if tee_color == "black" else (244, 243, 240)
    tee = Image.new("RGBA", (W, W), base + (255,))
    # varjostus: kevyt liukuväri alas (0 % puolivälissä -> ~8 % helmassa)
    shade = Image.linear_gradient("L").resize((W, W))
    shade = shade.point(lambda v: max(0, v - 128) // 6)
    dark = Image.new("RGBA", (W, W), (0, 0, 0, 255))
    tee = Image.composite(dark, tee, shade)
    tee.putalpha(mask)

    # kaulus
    cd = ImageDraw.Draw(tee)
    collar = (50, 50, 50, 255) if tee_color == "black" else (225, 223, 219, 255)
    cd.arc([395 * k, 22 * k, 605 * k, 145 * k], start=0, end=180, fill=collar, width=int(14 * k))

    # design rintaan
    design = load_design(slug, tee_color)
    dw = int(330 * k)
    dh = int(design.height * dw / design.width)
    max_h = int(330 * k)
    if dh > max_h:
        dw, dh = int(dw * max_h / dh), max_h
    design = design.resize((dw, dh), Image.LANCZOS)
    tee.alpha_composite(design, (int(W / 2 - dw / 2), int(215 * k)))

    # pudotusvarjo
    shadow = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    sh_mask = mask.filter(ImageFilter.GaussianBlur(18 * k)).point(lambda v: int(v * 0.35))
    shadow.putalpha(sh_mask)
    out = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    out.alpha_composite(shadow, (int(6 * k), int(16 * k)))
    out.alpha_composite(tee)
    return out.resize((width, width), Image.LANCZOS)


# ---------- valokuvamockupit (assets/photos/<garment>_<slug>_<color>.jpg) ----------
PHOTOS_DIR = ROOT / "assets" / "photos"


def photo_mockup(slug: str, color: str, slide: dict) -> Image.Image | None:
    garment = slide.get("garment") or ("hoodie" if int(hashlib.md5(
        (slug + (slide.get("headline") or "")).encode()).hexdigest(), 16) % 3 == 0 else "tee")
    for g in (garment, "tee", "hoodie"):
        p = PHOTOS_DIR / f"{g}_{slug}_{color}.jpg"
        if p.exists():
            return Image.open(p).convert("RGB")
    return None


def _photo_slide(slide: dict, size: tuple[int, int], photo: Image.Image) -> Image.Image:
    W, H = size
    bg = photo.getpixel((6, 6))
    fg = C["text_dark"] if sum(bg) > 380 else C["text_light"]
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    tall = H / W > 1.5
    pw = W if tall else int(W * 0.86)
    top = int(H * 0.30) if tall else H - pw - 20
    im.paste(photo.resize((pw, pw), Image.LANCZOS), ((W - pw) // 2, top))
    head = slide.get("headline") or ""
    if head:
        draw_block(d, head, "black", (70, int(H * 0.05), W - 70, top - 10), fg, 92 if tall else 80,
                   align="left" if slide.get("kind") == "meme" else "center")
    if slide.get("subline"):
        draw_block(d, slide["subline"], "semi", (80, int(H * 0.86), W - 80, int(H * 0.91)), fg, 46)
    _footer(d, size, fg)
    return im


# ---------- diat ----------
def _footer(draw, size, color):
    W, H = size
    b = CONFIG["brand"]
    f = font("mono", 30)
    draw.text((60, H - 80), b["handle"], font=f, fill=color)
    if not b.get("store_live", False):
        return
    host = urlparse(b["store_url"]).netloc or b["store_url"]
    draw.text((W - 60 - draw.textlength(host, font=f), H - 80), host, font=f, fill=color)


def render_slide(slide: dict, size: tuple[int, int]) -> Image.Image:
    W, H = size
    kind = slide["kind"]
    tee_color = slide.get("tee_color") or "black"
    slug = slide.get("product_slug") or ""
    tall = H / W > 1.5

    if kind in ("hook", "cta"):
        bg, fg = (C["bg_dark"], C["text_light"]) if kind == "hook" else (C["accent"], C["text_dark"])
        im = Image.new("RGB", size, bg)
        d = ImageDraw.Draw(im)
        top = int(H * 0.22)
        bottom = int(H * (0.62 if slide.get("subline") else 0.78))
        draw_block(d, slide["headline"] or "", "black", (80, top, W - 80, bottom), fg, 150)
        if slide.get("subline"):
            draw_block(d, slide["subline"], "semi", (100, bottom + 20, W - 100, int(H * 0.8)), fg, 60)
        if kind == "cta":
            pr = CONFIG["pricing"]
            draw_block(d, f"Tee {pr['tee']}  ·  Hoodie {pr['hoodie']}", "mono", (80, int(H * 0.82), W - 80, int(H * 0.88)), fg, 40)
        _footer(d, size, fg)
        return im

    # product / meme: valokuvamockup (selkäpainatus), jos löytyy
    photo = photo_mockup(slug, tee_color, slide) if slug else None
    if photo is not None:
        return _photo_slide(slide, size, photo)

    light_bg = tee_color == "black"
    bg = C["bg_light"] if light_bg else C["bg_dark"]
    fg = C["text_dark"] if light_bg else C["text_light"]
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    head = slide.get("headline") or ""
    if kind == "meme":
        text_box = (70, int(H * 0.06), W - 70, int(H * (0.30 if tall else 0.33)))
        draw_block(d, head, "black", text_box, fg, 96, align="left")
        tee_w = int(W * (0.92 if tall else 0.80))
        tee_top = int(H * (0.34 if tall else 0.36))
    else:
        tee_w = int(W * (1.0 if tall else 0.92))
        tee_top = int(H * (0.20 if tall else 0.12))
        if head:
            draw_block(d, head, "black", (70, int(H * 0.04), W - 70, tee_top - 10), fg, 80)
    if slug:
        mock = tee_mockup(slug, tee_color, tee_w)
        im.paste(mock, ((W - tee_w) // 2, tee_top), mock)
    if slide.get("subline"):
        draw_block(d, slide["subline"], "semi", (80, int(H * 0.84), W - 80, int(H * 0.90)), fg, 46)
    elif kind == "product":
        pr = CONFIG["pricing"]
        draw_block(d, f"Tee {pr['tee']}  ·  Hoodie {pr['hoodie']}", "mono", (80, int(H * 0.86), W - 80, int(H * 0.91)), fg, 36)
    _footer(d, size, fg)
    return im


# ---------- video ----------
def make_video(images: list[Path], out: Path) -> Path:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg puuttuu")
    dur = float(CONFIG["video"]["seconds_per_slide"])
    fps = int(CONFIG["video"]["fps"])
    frames = int(dur * fps)
    args = ["ffmpeg", "-y", "-loglevel", "error"]
    for img in images:
        args += ["-i", str(img)]
    music = sorted(MUSIC_DIR.glob("*.mp3")) + sorted(MUSIC_DIR.glob("*.m4a"))
    total = dur * len(images)
    if music:
        args += ["-stream_loop", "-1", "-i", str(random.choice(music))]
    else:
        args += ["-f", "lavfi", "-t", str(total), "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    parts = []
    for i in range(len(images)):
        zoom = "min(zoom+0.0007,1.06)" if i % 2 == 0 else "if(eq(on,1),1.06,max(zoom-0.0007,1.0))"
        parts.append(
            f"[{i}:v]scale=2160:3840,zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s=1080x1920:fps={fps},fade=t=in:st=0:d=0.2,setsar=1[v{i}]")
    concat = "".join(f"[v{i}]" for i in range(len(images))) + f"concat=n={len(images)}:v=1:a=0[v]"
    a_idx = len(images)
    audio = f"[{a_idx}:a]atrim=0:{total},afade=t=out:st={max(total - 1, 0)}:d=1[a]"
    args += ["-filter_complex", ";".join(parts + [concat, audio]), "-map", "[v]", "-map", "[a]",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps), "-preset", "medium", "-crf", "20",
             "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)]
    subprocess.run(args, check=True)
    return out


# ---------- koko postaus ----------
def media_hash(plan: dict) -> str:
    key = json.dumps([plan["format"], plan["slides"]], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def render_post(post: dict) -> dict:
    plan = post["plan"]
    out_dir = OUTPUT_DIR / post["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    slides = plan["slides"][:10]
    feed, vertical = [], []
    for i, s in enumerate(slides):
        p = out_dir / f"feed_{i:02d}.jpg"
        render_slide(s, FEED).save(p, "JPEG", quality=92)
        feed.append(p)
        v = out_dir / f"vertical_{i:02d}.jpg"
        render_slide(s, VERTICAL).save(v, "JPEG", quality=92)
        vertical.append(v)
    video = None
    # TikTok ilman vahvistettua mediadomainia ottaa vain videoita -> tehdään video aina kun TikTok on mukana
    if plan["format"] == "video" or ("tiktok" in plan.get("platforms", []) and len(vertical) >= 1):
        video = make_video(vertical, out_dir / "video.mp4")
    return {
        "feed": [str(p) for p in feed],
        "vertical": [str(p) for p in vertical],
        "video": str(video) if video else None,
        "media_hash": media_hash(plan),
    }
