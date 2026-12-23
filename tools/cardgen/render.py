"""글리온 스타일 카드뉴스 렌더러 (HTML → headless Chrome → 1080x1350 PNG/JPG).

사용법:
  python tools/cardgen/render.py <spec.json> <출력폴더>

spec.json 예시:
{
  "slides": [
    {"type": "cover", "kicker": "교계", "title": "신앙 확신은 높지만<br>시민 의식은 <y>낮았다</y>",
     "sub": "개신교인 영적 성숙도 조사 결과", "photo": "photo.jpg"},
    {"type": "text", "heading": "조사, <hl>어떻게</hl> 했나요?", "photo": "(선택) 본문 위 사진",
     "body": ["첫 문단 <b>강조</b>", "둘째 문단"],
     "stats": [["71.5점", "신앙의 확신"], ["63.1점", "시민의식"]]},
    {"type": "quote", "quote": "인용문 <y>강조</y>…", "name": "홍길동 교수", "role": "○○대학교"},
    {"type": "end", "title": "자세한 내용은<br><y>기사 원문</y>에서", "cta": "프로필 링크에서 기사 보기",
     "photo": "photo.jpg"}
  ]
}
다른 디자인: 최상위에 "style": "magazine" | "poster" (styles.py 참고). "light_bg": "#eef2f8" 로 밝은 페이지 배경색 변경.
태그: <y>노란 글자</y>, <hl>노란 밑줄 강조</hl>, <b>굵게</b>, <br> 줄바꿈.
본문이 넘치면 글자 크기를 자동으로 줄인다. photo 경로는 spec.json 기준 상대경로.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FONT_DIR = ROOT / "assets" / "fonts"

CHROME_CANDIDATES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]


def _fontface():
    css = []
    for w, n in (("Regular", 400), ("Medium", 500), ("Bold", 700), ("Black", 900)):
        f = FONT_DIR / f"Pretendard-{w}.otf"
        if f.exists():
            css.append(f"@font-face{{font-family:'Pretendard';font-weight:{n};src:url('{f.as_uri()}')}}")
    # SemiBold/ExtraBold 는 가까운 굵기로 대체
    return "\n".join(css)


CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1350px;overflow:hidden}
body{font-family:'Pretendard',sans-serif;letter-spacing:-0.02em;word-break:keep-all;overflow-wrap:break-word;-webkit-font-smoothing:antialiased}
.card{position:relative;width:1080px;height:1350px;overflow:hidden}
.dark{background:radial-gradient(120% 80% at 85% 0%,#2a3680 0%,#18215a 40%,#111842 100%);color:#fff}
.light{background:#f5f3ee;color:#141c48}
.hdr{position:absolute;top:80px;left:96px;right:96px;display:flex;align-items:center;justify-content:space-between;z-index:5}
.brand{display:flex;align-items:center;gap:14px;font-weight:900;font-size:30px;letter-spacing:-0.01em}
.brand i{width:34px;height:34px;border-radius:50%;background:#ffd23f;display:block}
.prog{display:flex;align-items:center;gap:16px;font-weight:700;font-size:24px;opacity:.9}
.bars{display:flex;gap:6px}
.bars b{width:22px;height:6px;border-radius:3px;background:currentColor;opacity:.2}
.bars b.on{background:#ffd23f;opacity:1}
.light .bars b.on{background:#141c48}
.num{font-weight:900;font-size:30px;color:#c9a100;letter-spacing:.04em;display:flex;align-items:center;gap:18px;margin-bottom:36px}
.dark .num{color:#ffd23f}
.num:after{content:"";width:80px;height:3px;background:currentColor}
h2{font-weight:900;font-size:76px;line-height:1.22;letter-spacing:-0.035em}
hl{background:linear-gradient(transparent 58%,#ffd23f 58%,#ffd23f 92%,transparent 92%);padding:0 4px;margin:0 -4px}
y{color:#ffd23f}
.light y{color:#b88f00}
.body p{font-size:var(--fs,40px);line-height:1.68;font-weight:500;color:#2c3460;margin-top:28px}
.body p:first-child{margin-top:52px}
.body b{font-weight:900;color:#141c48}
.dark .body p{color:rgba(255,255,255,.85)}
.dark .body b{color:#fff}
.content{position:absolute;left:96px;right:96px;top:200px;bottom:220px;display:flex;flex-direction:column;justify-content:center}
.foot{position:absolute;left:96px;right:96px;bottom:64px;display:flex;justify-content:space-between;align-items:center;font-size:24px;font-weight:500;opacity:.55}
.stats{display:flex;gap:20px;margin-top:44px}
.stat{flex:1;background:#141c48;color:#fff;border-radius:20px;padding:26px 28px}
.stat .v{font-size:48px;font-weight:900;color:#ffd23f;letter-spacing:-0.02em}
.stat .l{font-size:26px;font-weight:700;opacity:.75;margin-top:4px}
"""


PALETTES = {
    # 성탄 시즌: 깊은 초록 + 금색, 밝은 카드는 크림색 + 와인색 강조
    "christmas": """
.dark{background:radial-gradient(120% 80% at 85% 0%,#1f5a43 0%,#123d2e 45%,#0b2a20 100%)!important}
.light{background:#fbf6ec!important;color:#3a1218}
.brand i{background:#e8b84a}
.bars b.on{background:#e8b84a}
.light .bars b.on{background:#9b1c2c}
y{color:#f1c75b}.light y{color:#9b1c2c}
hl{background:linear-gradient(transparent 58%,#f3d27a 58%,#f3d27a 92%,transparent 92%)}
.num{color:#9b1c2c}.dark .num{color:#f1c75b}
.body p{color:#4a2a2e}.body b{color:#7d1524}
.stat{background:#123d2e}.stat .v{color:#f1c75b}
""",
}
PALETTE = ""
ACCENT = None  # spec "accent": {"main": 노랑 대체색, "deep": 밝은 페이지 글씨색, "soft": 밑줄 강조색, "on": 버튼 글씨색}


def christmas_art(width=1080, top=150):
    """성탄 표지 그림(담백한 평면 일러스트): 작은 별, 언덕 위 마구간과 나무 실루엣, 드문 눈송이."""
    import random
    rnd = random.Random(7)
    flakes = "".join(
        f'<circle cx="{rnd.randint(30, 1050)}" cy="{rnd.randint(20, 420)}" r="{rnd.choice([2, 3])}" fill="#fff" opacity=".35"/>'
        for _ in range(22))
    return f"""<svg style="position:absolute;left:0;top:{top}px" width="{width}" height="640" viewBox="0 0 1080 640">
{flakes}
<defs><radialGradient id="glow" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#fff3c9" stop-opacity=".55"/><stop offset=".35" stop-color="#f1c75b" stop-opacity=".18"/><stop offset="1" stop-color="#f1c75b" stop-opacity="0"/></radialGradient></defs>
<circle cx="700" cy="170" r="150" fill="url(#glow)"/>
<g stroke="#f1c75b" stroke-linecap="round" opacity=".45">
 <line x1="700" y1="92" x2="700" y2="40" stroke-width="3"/><line x1="700" y1="248" x2="700" y2="300" stroke-width="3"/>
 <line x1="622" y1="170" x2="570" y2="170" stroke-width="3"/><line x1="778" y1="170" x2="830" y2="170" stroke-width="3"/>
 <line x1="650" y1="120" x2="625" y2="95" stroke-width="2"/><line x1="750" y1="120" x2="775" y2="95" stroke-width="2"/>
 <line x1="650" y1="220" x2="625" y2="245" stroke-width="2"/><line x1="750" y1="220" x2="775" y2="245" stroke-width="2"/>
</g>
<path d="M700 128 L710 160 L742 170 L710 180 L700 212 L690 180 L658 170 L690 160 Z" fill="#f1c75b"/>
<path d="M0 540 C220 500 380 505 560 525 C760 548 900 520 1080 500 L1080 640 L0 640 Z" fill="#0e3326"/>
<g transform="translate(615 425)" fill="#082219">
 <path d="M0 110 L0 45 L85 0 L170 45 L170 110 Z"/>
 <rect x="68" y="60" width="34" height="50" fill="#f1c75b" opacity=".75"/>
</g>
<g fill="#082219"><path d="M180 525 l34 -92 l34 92 z"/><path d="M236 522 l24 -64 l24 64 z"/><path d="M880 508 l30 -84 l30 84 z"/></g>
</svg>"""


def bars(n, total):
    return "".join(f'<b class="{"on" if i < n else ""}"></b>' for i in range(total))


def deco_html(sl, base):
    """누끼(투명 PNG) 등 장식 이미지: {"deco": "cut.png", "deco_style": "right:0;bottom:0;height:560px"}"""
    if not sl.get("deco") or not (base / sl["deco"]).exists():
        return ""
    style = sl.get("deco_style", "right:40px;bottom:0;height:560px")
    return f'<img src="{esc_path(base / sl["deco"])}" style="position:absolute;{style};z-index:2;filter:drop-shadow(0 20px 30px rgba(0,0,0,.25))">'


def page(n, total, theme, inner, foot=True):
    swipe = "<span>넘겨서 보기 →</span>" if n < total else ""
    f = f'<div class="foot"><span>christian.nocutnews.co.kr</span>{swipe}</div>' if foot else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{_fontface()}{CSS}{PALETTE}</style></head>
<body><div class="card {theme}">
<div class="hdr"><div class="brand"><i></i>CBS 크리스천노컷뉴스</div>
<div class="prog"><div class="bars">{bars(n, total)}</div><span>{n}/{total}</span></div></div>
{inner}{f}<!--DECO--></div>
<script>
// 본문이 영역을 넘치면 글자 크기를 줄인다
(function(){{const c=document.querySelector('.content');if(!c)return;let fs=40;
 const over=()=>Math.max(c.scrollHeight,(c.firstElementChild||c).offsetHeight)>c.clientHeight+2;
 while(over()&&fs>30){{fs-=2;c.style.setProperty('--fs',fs+'px');}}
 let h=document.querySelector('.content h2');let hs=76;
 while(over()&&h&&hs>56){{hs-=4;h.style.fontSize=hs+'px';}}
}})();
</script></body></html>"""


def esc_path(p: Path) -> str:
    return p.resolve().as_uri()


def slide_html(sl, n, total, base: Path):
    html = _slide_html(sl, n, total, base).replace("<!--DECO-->", deco_html(sl, base))
    if PALETTE == PALETTES["christmas"]:  # 인라인 노랑·남색을 성탄 금색·초록으로
        html = html.replace("#ffd23f", "#e8b84a").replace("#141c48", "#0b2a20").replace("rgba(17,24,66", "rgba(11,42,32")
    if ACCENT:  # 노란 강조색 전체를 다른 색으로 (예: 성탄 버건디)
        a = ACCENT
        html = html.replace("#ffd23f 58%,#ffd23f 92%", f"{a['soft']} 58%,{a['soft']} 92%")
        html = html.replace("background:#ffd23f;color:#141c48", f"background:{a['main']};color:{a.get('on', '#fff')}")
        html = html.replace("#ffd23f", a["main"]).replace("#c9a100", a["deep"]).replace("#b88f00", a["deep"])
        html = html.replace("rgba(255,210,63", "rgba(%d,%d,%d" % tuple(int(a["main"][i:i + 2], 16) for i in (1, 3, 5)))
    return html


def _slide_html(sl, n, total, base: Path):
    t = sl["type"]
    if t == "cover":
        photo = sl.get("photo")
        bg = ""
        if photo and sl.get("photo_box") and (base / photo).exists():
            # 사진을 위쪽 액자처럼 (신간 소개 등 가로 사진이 잘리면 안 될 때)
            bg = f"""<div style="position:absolute;left:96px;right:96px;top:190px;height:{sl.get('photo_h', 500)}px;border-radius:28px;background:url('{esc_path(base / photo)}') {sl.get('photo_pos', 'center')}/cover;box-shadow:0 30px 60px rgba(0,0,0,.4)"></div>"""
        elif photo and (base / photo).exists() and sl.get("clear"):
            # 푸른 필터 없이 원본 색감 그대로, 글씨 자리만 아래쪽을 검게
            bg = f"""<div style="position:absolute;inset:0;background:url('{esc_path(base / photo)}') {sl.get('photo_pos', 'center 30%')}/cover"></div>
<div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,.55) 0%,rgba(0,0,0,0) 14%,rgba(0,0,0,0) 40%,rgba(0,0,0,.55) 58%,rgba(0,0,0,.88) 78%,rgba(0,0,0,.92) 100%)"></div>"""
        elif photo and (base / photo).exists():
            bg = f"""<div style="position:absolute;inset:0;background:url('{esc_path(base / photo)}') {sl.get('photo_pos', 'center 30%')}/cover"></div>
<div style="position:absolute;inset:0;background:#1a2a8a;mix-blend-mode:color;opacity:.35"></div>
<div style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(17,24,66,.85) 0%,rgba(17,24,66,.3) 18%,rgba(17,24,66,.5) 45%,#141c48 70%,#141c48 100%)"></div>"""
        elif PALETTE == PALETTES["christmas"]:
            bg = christmas_art()
        else:
            bg = """<svg style="position:absolute;left:0;top:190px" width="1080" height="560" viewBox="0 0 1080 560">
  <circle cx="420" cy="280" r="210" fill="none" stroke="rgba(255,255,255,.13)" stroke-width="2"/>
  <circle cx="660" cy="280" r="210" fill="none" stroke="rgba(255,210,63,.55)" stroke-width="2"/>
  <line x1="0" y1="280" x2="1080" y2="280" stroke="rgba(255,255,255,.22)" stroke-width="3" stroke-dasharray="14 12"/>
  <circle cx="540" cy="280" r="10" fill="#ffd23f"/></svg>"""
        sub = f'<p style="margin-top:36px;font-size:{sl.get("sub_size", 38)}px;font-weight:{sl.get("sub_weight", 500)};color:rgba(255,255,255,.88);line-height:1.45">{sl["sub"]}</p>' if sl.get("sub") else ""
        kicker = f'<div style="display:inline-block;background:#ffd23f;color:#141c48;font-weight:900;font-size:30px;padding:10px 22px;border-radius:8px;margin-bottom:36px">{sl["kicker"]}</div>' if sl.get("kicker") else ""
        size = sl.get("title_size", 96)
        # 성탄 등 계절 포인트: 붉은 가로줄 (rule: {"top": px, "color":..., "h": px, "full": bool} 또는 "title")
        rule, rule_title = "", ""
        r = sl.get("rule")
        if r == "title":
            rule_title = '<div style="width:120px;height:8px;background:#d4202c;border-radius:4px;margin-top:34px"></div>'
        elif isinstance(r, dict):
            x = "0" if r.get("full", True) else "96px"
            top, h, col = r.get("top", 640), r.get("h", 8), r.get("color", "#d4202c")
            st = r.get("style", "line")
            if st == "ribbon":  # 붉은 리본 + 위아래 가는 금색선 (빈티지 성탄 카드)
                rule = f'<div style="position:absolute;left:{x};right:{x};top:{top}px;height:{h}px;background:{col};box-shadow:0 -10px 0 -6px #d9b45a,0 10px 0 -6px #d9b45a"></div>'
            elif st == "tri":  # 빨강-초록-빨강 성탄 스트라이프
                rule = f'<div style="position:absolute;left:{x};right:{x};top:{top}px;height:{h}px;background:linear-gradient(180deg,{col} 0 38%,#1f6b3a 38% 62%,{col} 62% 100%)"></div>'
            else:
                rule = f'<div style="position:absolute;left:{x};right:{x};top:{top}px;height:{h}px;background:{col}"></div>'
        inner = f"""{bg}{rule}
<div style="position:absolute;left:96px;right:96px;bottom:170px">{kicker}
  <h1 style="font-weight:900;font-size:{size}px;line-height:1.17;letter-spacing:-0.045em;text-shadow:0 4px 30px rgba(0,0,0,.3)">{sl["title"]}</h1>{rule_title}{sub}
</div>
<div class="foot" style="opacity:.7"><span></span><span>넘겨서 보기 →</span></div>"""
        return page(n, total, "dark", inner, foot=False)

    if t == "text":
        theme = sl.get("theme", "light")
        kicker = f'<div style="font-size:38px;font-weight:700;color:#7a7f9e;margin-bottom:14px">{sl["kicker"]}</div>' if sl.get("kicker") else ""
        paras = "".join(f"<p>{x}</p>" for x in sl.get("body", []))
        stats = ""
        if sl.get("stats"):
            stats = '<div class="stats">' + "".join(
                f'<div class="stat"><div class="v">{v}</div><div class="l">{lbl}</div></div>' for v, lbl in sl["stats"]) + "</div>"
        img = ""
        if sl.get("photo") and (base / sl["photo"]).exists():
            img = f"""<div style="height:{sl.get('photo_h', 400)}px;border-radius:24px;margin-bottom:48px;background:url('{esc_path(base / sl['photo'])}') {sl.get('photo_pos', 'center')}/cover;box-shadow:0 20px 40px rgba(20,28,72,.18)"></div>"""
        inner = f"""<div class="content"><div>{img}
  <div class="num">{sl.get("num", sl.get("_auto_num", n)):02d}</div>{kicker}
  <h2>{sl["heading"]}</h2>{stats}
  <div class="body">{paras}</div></div>
</div>"""
        return page(n, total, theme, inner)

    if t == "quote":
        role = f'<div style="font-size:30px;font-weight:500;opacity:.7;margin-top:6px">{sl["role"]}</div>' if sl.get("role") else ""
        inner = f"""<div class="content" style="justify-content:flex-start;top:210px;bottom:330px"><div>
  <svg width="100" height="80" viewBox="0 0 120 96"><path fill="#ffd23f" d="M0 96V58C0 24 16 6 48 0l6 14C36 20 28 32 27 46h25v50H0zm66 0V58c0-34 16-52 48-58l6 14c-18 6-26 18-27 32h25v50H66z"/></svg>
  <div class="body"><p style="font-size:calc(var(--fs,40px) + 6px);line-height:1.6;font-weight:700;color:#fff;margin-top:36px">{sl["quote"]}</p></div>
  <div style="text-align:right;margin-top:20px"><svg width="70" height="56" viewBox="0 0 120 96" style="transform:rotate(180deg)"><path fill="#ffd23f" d="M0 96V58C0 24 16 6 48 0l6 14C36 20 28 32 27 46h25v50H0zm66 0V58c0-34 16-52 48-58l6 14c-18 6-26 18-27 32h25v50H66z"/></svg></div></div>
</div>
<div style="position:absolute;left:96px;right:96px;bottom:150px;display:flex;align-items:center;gap:24px;border-top:1px solid rgba(255,255,255,.16);padding-top:40px">
  <div style="width:8px;height:84px;background:#ffd23f;border-radius:4px"></div>
  <div><div style="font-size:42px;font-weight:900">{sl["name"]}</div>{role}</div>
</div>"""
        return page(n, total, "dark", inner, foot=False)

    if t == "end":
        # 2026-12-23 사용자 확정: 마지막 장 = 인스타 소개 문구 + "가장 정확한 교계 뉴스", 사진 없음
        sl = {"title": "소외 이웃을 살피고<br>교회 개혁에 힘씁니다", "title_size": 46, "sub_size": 72,
              "sub": "<y>가장 정확한 교계 뉴스</y>,<br>CBS 크리스천노컷뉴스", **sl}
        photo = sl.get("photo") if sl.get("keep_photo") else None
        thumb = ""
        art = christmas_art(top=720) if (not photo and PALETTE == PALETTES["christmas"]) else ""
        if photo and (base / photo).exists():
            thumb = f"""<div style="margin-top:{44 if sl.get('sub') else 56}px;height:{340 if sl.get('sub') else 460}px;border-radius:28px;overflow:hidden;background:url('{esc_path(base / photo)}') center/cover;box-shadow:0 30px 60px rgba(0,0,0,.35)"></div>"""
        sub = f'<div style="margin-top:{sl.get("sub_gap", 140)}px;font-size:{sl.get("sub_size", 40)}px;line-height:1.2;font-weight:900;letter-spacing:-0.035em;color:#fff">{sl["sub"]}</div>' if sl.get("sub") else ""
        inner = f"""{art}<div style="position:absolute;left:96px;right:96px;top:{sl.get('top', 370)}px">
  <h2 style="font-size:{sl.get('title_size', 86)}px;line-height:1.2">{sl.get("title", "자세한 내용은<br><y>기사 원문</y>에서")}</h2>{sub}{thumb}
  <div style="margin-top:48px;display:inline-flex;align-items:center;gap:18px;background:#ffd23f;color:#141c48;border-radius:999px;padding:24px 44px;font-size:40px;font-weight:900">
    {sl.get("cta", "프로필 링크에서 기사 보기")} →</div>
</div>"""
        return page(n, total, "dark", inner)

    raise ValueError(f"알 수 없는 슬라이드 type: {t}")



def chrome():
    for c in CHROME_CANDIDATES:
        if shutil.which(c):
            return c
    raise RuntimeError("Chrome/Chromium 을 찾지 못했습니다.")


def _has_blank_patch(png: Path) -> bool:
    """headless Chrome 가 가끔 화면 일부를 흰 사각형으로 남기는 오류 감지 (카드 배경엔 순백이 없음)."""
    try:
        from PIL import Image
    except ImportError:
        return False
    im = Image.open(png).convert("RGB")
    w, h = im.size
    pts = [(2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3), (w // 2, h - 3), (w - 3, h // 2)]
    return any(im.getpixel(p) == (255, 255, 255) for p in pts)


def tone_css(img_path: Path) -> str:
    """표지 사진에서 어두운 중간 톤을 뽑아 남색 페이지 배경을 그 색으로 바꾼다."""
    from PIL import Image
    import colorsys
    im = Image.open(img_path).convert("RGB")
    im.thumbnail((200, 200))
    px = [c for c in im.getdata() if 35 < (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) < 150]
    px = px or list(im.getdata())
    # 채도 있는 픽셀 위주로 평균 색상(hue)과 채도
    sat = [c for c in px if colorsys.rgb_to_hsv(*(v / 255 for v in c))[1] > 0.18] or px
    r = sum(c[0] for c in sat) / len(sat); g = sum(c[1] for c in sat) / len(sat); b = sum(c[2] for c in sat) / len(sat)
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    s = min(max(s, 0.35), 0.6)

    def col(val, sat=s):
        rr, gg, bb = colorsys.hsv_to_rgb(h, sat, val)
        return "#%02x%02x%02x" % (round(rr * 255), round(gg * 255), round(bb * 255))
    c0, c1, c2 = col(0.42), col(0.27), col(0.17)
    return f".dark{{background:radial-gradient(120% 80% at 85% 0%,{c0} 0%,{c1} 40%,{c2} 100%)}}"


def render(spec_path: Path, out_dir: Path):
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    base = spec_path.parent
    slides = spec["slides"]
    total = len(slides)
    global PALETTE, ACCENT
    PALETTE = PALETTES.get(spec.get("palette", ""), "")
    ACCENT = spec.get("accent")
    if spec.get("tone_from") and (base / spec["tone_from"]).exists():  # 표지 사진에서 뽑은 색으로 남색 페이지 대체
        PALETTE += tone_css(base / spec["tone_from"])
    if spec.get("light_bg"):  # 밝은 페이지 배경색 (기본 베이지 대신)
        PALETTE += ".light{background:%s}" % spec["light_bg"]
    k = 0
    for sl in slides:  # 번호는 text 슬라이드끼리만 01부터 (표지·발언·끝 페이지 제외)
        if sl.get("type") == "text":
            k += 1
            sl["_auto_num"] = k
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    outs = []
    style = spec.get("style")
    if style:
        sys.path.insert(0, str(HERE))
        import styles
        draw = styles.STYLES[style]
    for i, sl in enumerate(slides, 1):
        html = draw(sl, i, total, base) if style else slide_html(sl, i, total, base)
        hp = tmp / f"s{i:02d}.html"
        hp.write_text(html, encoding="utf-8")
        png = out_dir / f"card_{i:02d}.png"
        for _try in range(3):
            subprocess.run([chrome(), "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                            "--allow-file-access-from-files", "--force-device-scale-factor=1",
                            "--virtual-time-budget=3000", "--window-size=1080,1350",
                            f"--screenshot={png}", hp.as_uri()],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not _has_blank_patch(png):
                break
            print(f"  {png.name}: 흰 사각형 렌더 오류 → 다시 렌더", file=sys.stderr)
        outs.append(png)
    shutil.rmtree(tmp, ignore_errors=True)
    return outs


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    for p in render(Path(sys.argv[1]), Path(sys.argv[2])):
        print(p)
