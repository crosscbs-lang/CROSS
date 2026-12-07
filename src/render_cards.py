"""카드뉴스 이미지 렌더링 (피드 1080x1350, 릴스 프레임 1080x1920)."""
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .common import ROOT

FEED_SIZE = (1080, 1350)
REELS_SIZE = (1080, 1920)

_FONT_DIRS = [
    os.environ.get("FONT_DIR", ""),
    str(ROOT / "assets" / "fonts"),
    "/usr/share/fonts/opentype/noto",
    "/usr/share/fonts/noto-cjk",
    "/usr/share/fonts/truetype/noto",
]


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    """weight: Regular | Medium | Bold | Black. Noto Sans CJK 의 KR 페이스(index 1) 사용.
    assets/fonts 에 Pretendard-*.otf 등을 넣으면 우선 사용."""
    for d in _FONT_DIRS:
        if not d:
            continue
        for name, idx in ((f"Pretendard-{weight}.otf", 0), (f"NotoSansKR-{weight}.ttf", 0),
                          (f"NotoSansCJK-{weight}.ttc", 1), (f"NotoSansCJKkr-{weight}.otf", 0)):
            p = Path(d) / name
            if p.exists():
                return ImageFont.truetype(str(p), size, index=idx)
    raise FileNotFoundError("한글 폰트를 찾지 못했습니다. fonts-noto-cjk 설치 또는 assets/fonts 에 폰트를 넣어주세요.")


def hex2rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def wrap(draw, text: str, fnt, max_w: int) -> list[str]:
    """한글 줄바꿈: 띄어쓰기 기준, 너무 긴 단어는 글자 단위."""
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            cand = f"{cur} {word}".strip()
            if draw.textlength(cand, font=fnt) <= max_w:
                cur = cand
                continue
            if cur:
                lines.append(cur)
            cur = ""
            for ch in word:
                if draw.textlength(cur + ch, font=fnt) > max_w:
                    lines.append(cur)
                    cur = ch
                else:
                    cur += ch
        lines.append(cur)
    return [ln for ln in lines if ln != ""] or [""]


def fit_text(draw, text, weight, max_w, max_lines, start, min_size):
    size = start
    while size >= min_size:
        f = font(weight, size)
        lines = wrap(draw, text, f, max_w)
        if len(lines) <= max_lines:
            return f, lines
        size -= 4
    f = font(weight, min_size)
    lines = wrap(draw, text, f, max_w)[:max_lines]
    lines[-1] = lines[-1].rstrip()[:-1] + "…"
    return f, lines


def draw_lines(draw, xy, lines, fnt, fill, spacing=1.35):
    x, y = xy
    lh = int(fnt.size * spacing)
    for ln in lines:
        draw.text((x, y), ln, font=fnt, fill=fill)
        y += lh
    return y


def cover_fit(img: Image.Image, size) -> Image.Image:
    return ImageOps.fit(img.convert("RGB"), size, method=Image.LANCZOS, centering=(0.5, 0.4))


def _gradient(size, top_alpha=0, bottom_alpha=235, start=0.35):
    w, h = size
    g = Image.new("L", (1, h))
    for y in range(h):
        t = max(0.0, (y / h - start) / (1 - start))
        g.putpixel((0, y), int(top_alpha + (bottom_alpha - top_alpha) * min(1, t * 1.15)))
    return g.resize((w, h))


def _logo(brand):
    p = ROOT / brand.get("logo_path", "")
    if brand.get("logo_path") and p.exists():
        return Image.open(p).convert("RGBA")
    return None


def _brand_tag(draw, canvas, brand, x, y, color, size=34):
    logo = _logo(brand)
    if logo:
        lh = int(size * 1.6)
        logo = logo.resize((int(logo.width * lh / logo.height), lh), Image.LANCZOS)
        canvas.paste(logo, (x, y), logo)
        return
    f = font("Bold", size)
    draw.text((x, y), brand["name"], font=f, fill=color)


def _page_dots(draw, W, y, idx, total, color_on, color_off):
    r, gap = 7, 26
    x0 = W // 2 - (total - 1) * gap // 2
    for i in range(total):
        c = color_on if i == idx else color_off
        draw.ellipse((x0 + i * gap - r, y - r, x0 + i * gap + r, y + r), fill=c)


# ---------------------------------------------------------------- slides

def render_cover(size, brand, summary, photo_path, idx, total):
    W, H = size
    primary, accent = hex2rgb(brand["primary"]), hex2rgb(brand["accent"])
    if photo_path and Path(photo_path).exists():
        bg = cover_fit(Image.open(photo_path), size)
    else:
        bg = Image.new("RGB", size, primary)
    dark = Image.new("RGB", size, (8, 14, 30))
    canvas = Image.composite(dark, bg, _gradient(size))
    d = ImageDraw.Draw(canvas)
    pad = 72

    _brand_tag(d, canvas, brand, pad, 64, (255, 255, 255))

    # 제목 (아래쪽 정렬)
    title_max_lines = 4 if H < 1600 else 5
    tf, tlines = fit_text(d, summary["cover_title"], "Black", W - pad * 2, title_max_lines, 92, 60)
    lh = int(tf.size * 1.28)
    bottom_margin = 150 if H < 1600 else 360
    ty = H - bottom_margin - lh * len(tlines)

    # 키커(라벨)
    kicker = summary.get("cover_kicker", "").strip()
    if kicker:
        kf = font("Bold", 36)
        kw = int(d.textlength(kicker, font=kf))
        ky = ty - 90
        d.rounded_rectangle((pad, ky, pad + kw + 44, ky + 62), radius=31, fill=accent)
        d.text((pad + 22, ky + 9), kicker, font=kf, fill=primary)

    draw_lines(d, (pad, ty), tlines, tf, (255, 255, 255), spacing=1.28)
    _page_dots(d, W, H - 70 if H < 1600 else H - 280, idx, total, accent, (140, 148, 165))
    return canvas


def render_body(size, brand, slide, n, idx, total, photo_path=None):
    W, H = size
    primary, accent = hex2rgb(brand["primary"]), hex2rgb(brand["accent"])
    bg, fg = hex2rgb(brand["body_bg"]), hex2rgb(brand["body_text"])
    canvas = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(canvas)
    pad = 84
    top = 0 if H < 1600 else 250

    # 상단 바
    d.rectangle((0, top, W, top + 130), fill=primary)
    _brand_tag(d, canvas, brand, pad, top + 42, (255, 255, 255), size=32)
    pf = font("Medium", 30)
    pg = f"{idx + 1} / {total}"
    d.text((W - pad - d.textlength(pg, font=pf), top + 48), pg, font=pf, fill=(255, 255, 255))

    y = top + 230
    nf = font("Black", 120)
    d.text((pad, y), f"{n:02d}", font=nf, fill=accent)
    y += 170

    heading = slide.get("heading", "").strip()
    if heading:
        hf, hl = fit_text(d, heading, "Black", W - pad * 2, 2, 68, 50)
        y = draw_lines(d, (pad, y), hl, hf, primary, spacing=1.25) + 20
        d.rectangle((pad, y, pad + 90, y + 8), fill=accent)
        y += 60

    avail = (H - (0 if H < 1600 else 300)) - 120 - y
    bf, bl = fit_text(d, slide["body"], "Medium", W - pad * 2, max(3, avail // 70), 50, 38)
    y = draw_lines(d, (pad, y), bl, bf, fg, spacing=1.6)

    # 남는 공간에 기사 사진을 둥근 사각형으로 (장마다 다른 부분을 크롭)
    bottom = H - (130 if H < 1600 else 380)
    top_photo = max(y + 50, int(H * 0.58) if H < 1600 else int(H * 0.55))
    if photo_path and Path(photo_path).exists() and bottom - top_photo >= 260:
        box = (W - pad * 2, bottom - top_photo)
        cx = [0.5, 0.25, 0.75, 0.4, 0.6][n % 5]
        ph = ImageOps.fit(Image.open(photo_path).convert("RGB"), box, method=Image.LANCZOS, centering=(cx, 0.45))
        mask = Image.new("L", box, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, box[0], box[1]), radius=28, fill=255)
        canvas.paste(ph, (pad, top_photo), mask)

    _page_dots(d, W, H - 70 if H < 1600 else H - 280, idx, total, primary, (190, 190, 190))
    return canvas


def render_end(size, brand, article, idx, total):
    W, H = size
    primary, accent = hex2rgb(brand["primary"]), hex2rgb(brand["accent"])
    canvas = Image.new("RGB", size, primary)
    d = ImageDraw.Draw(canvas)
    pad = 84
    cy = H // 2 - 220
    f1 = font("Medium", 44)
    f2 = font("Black", 78)
    d.text((pad, cy), "더 자세한 소식은", font=f1, fill=(220, 226, 240))
    y = draw_lines(d, (pad, cy + 80), ["프로필 링크에서", "기사 전문 확인"], f2, (255, 255, 255), spacing=1.3)
    d.rectangle((pad, y + 30, pad + 120, y + 40), fill=accent)
    f3 = font("Bold", 40)
    d.text((pad, y + 90), brand["name"], font=f3, fill=(255, 255, 255))
    if brand.get("handle"):
        d.text((pad, y + 150), brand["handle"], font=font("Medium", 34), fill=accent)
    credit = f"출처: {brand['name']}" + (f" {article.reporter} 기자" if article.reporter else "")
    cf = font("Regular", 28)
    d.text((pad, H - (150 if H < 1600 else 380)), credit, font=cf, fill=(190, 200, 220))
    _page_dots(d, W, H - 70 if H < 1600 else H - 280, idx, total, accent, (120, 140, 180))
    return canvas


def render_all(summary, article, brand, photo_path, out_dir: Path, size=FEED_SIZE, prefix="card"):
    out_dir.mkdir(parents=True, exist_ok=True)
    slides = summary["slides"]
    total = len(slides) + 2
    paths = []
    imgs = [render_cover(size, brand, summary, photo_path, 0, total)]
    for i, s in enumerate(slides):
        imgs.append(render_body(size, brand, s, i + 1, i + 1, total, photo_path))
    imgs.append(render_end(size, brand, article, total - 1, total))
    for i, im in enumerate(imgs):
        p = out_dir / f"{prefix}_{i + 1:02d}.jpg"
        im.convert("RGB").save(p, "JPEG", quality=92, optimize=True)
        paths.append(p)
    return paths
