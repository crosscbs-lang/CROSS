"""render.py 의 기본(글리온) 디자인과 다른 카드 스타일.

spec.json 최상위에 "style": "magazine" 또는 "style": "poster" 를 넣으면 이 모듈로 그린다.
슬라이드 형식(cover/text/quote/end, kicker·title·sub·heading·body·photo·photo_h·photo_pos·quote·name)은 같다.
태그: <y>강조색 글자</y>, <hl>강조 밑줄·박스</hl>, <b>굵게</b>.

- magazine: 종이색 바탕 + 검정 글자 + 빨간 포인트, 제목은 명조(고운바탕), 사진은 모서리 없이 꽉 차게.
- poster:   짙은 초록·크림·빨강, 제목은 굵은 고딕(검은고딕), 사진은 기울어진 폴라로이드.
"""
from pathlib import Path

FONT_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "fonts"


def _uri(p: Path) -> str:
    return p.resolve().as_uri()


def _fonts():
    css = []
    for w, n in (("Regular", 400), ("Medium", 500), ("Bold", 700), ("Black", 900)):
        f = FONT_DIR / f"Pretendard-{w}.otf"
        if f.exists():
            css.append(f"@font-face{{font-family:'Pretendard';font-weight:{n};src:url('{f.as_uri()}')}}")
    for fam, fn in (("Batang", "GowunBatang-Bold.ttf"), ("BlackHan", "BlackHanSans-Regular.ttf")):
        f = FONT_DIR / fn
        if f.exists():
            css.append(f"@font-face{{font-family:'{fam}';src:url('{f.as_uri()}')}}")
    return "\n".join(css)


BASE = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1350px;overflow:hidden}
body{font-family:'Pretendard',sans-serif;letter-spacing:-0.02em;word-break:keep-all;overflow-wrap:break-word;-webkit-font-smoothing:antialiased}
.card{position:relative;width:1080px;height:1350px;overflow:hidden}
.fit p{font-size:var(--fs,40px)}
"""

FIT_JS = """<script>
(function(){const c=document.querySelector('.fit');if(!c)return;let fs=parseInt(getComputedStyle(c).getPropertyValue('--fs'))||40;
 const over=()=>c.scrollHeight>c.clientHeight+2;
 while(over()&&fs>28){fs-=2;c.style.setProperty('--fs',fs+'px');}
 const h=c.querySelector('h2');let hs=h?parseInt(getComputedStyle(h).fontSize):0;
 while(over()&&h&&hs>52){hs-=4;h.style.fontSize=hs+'px';}
})();
</script>"""


def _doc(css, body):
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{_fonts()}{BASE}{css}</style></head>
<body>{body}{FIT_JS}</body></html>"""


def _photo(sl, base):
    p = sl.get("photo")
    return (base / p) if p and (base / p).exists() else None


# ───────────────────────── magazine ─────────────────────────
MAG = """
.card{background:#f3eee4;color:#161616}
.top{position:absolute;left:80px;right:80px;top:64px;display:flex;justify-content:space-between;align-items:flex-end;
 font-weight:700;font-size:24px;letter-spacing:.06em;padding-bottom:18px;border-bottom:2px solid #161616;z-index:3}
.top .pg{font-family:'Batang';font-size:30px;letter-spacing:0}
.top .pg em{font-style:normal;color:#c8102e}
.kick{display:inline-block;font-weight:800;font-size:28px;color:#c8102e;letter-spacing:.02em;margin-bottom:22px}
.kick:before{content:"";display:inline-block;width:40px;height:4px;background:#c8102e;vertical-align:middle;margin-right:14px}
h1,h2{font-family:'Batang';font-weight:700;letter-spacing:-0.03em}
h2{font-size:78px;line-height:1.24}
y{color:#c8102e}
hl{box-shadow:inset 0 -18px 0 rgba(200,16,46,.22)}
.fit p{line-height:1.7;font-weight:500;color:#2f2f2f;margin-top:26px}
.fit p b{font-weight:800;color:#161616}
.foot{position:absolute;left:80px;right:80px;bottom:56px;display:flex;justify-content:space-between;font-size:22px;font-weight:600;color:#6b665c}
.big{position:absolute;font-family:'Batang';font-size:420px;line-height:1;color:transparent;-webkit-text-stroke:2px rgba(22,22,22,.12)}
"""


def _mag_top(n, total, dark=False):
    col = "#fff" if dark else "#161616"
    return (f'<div class="top" style="color:{col};border-color:{col}"><span>CBS 크리스천노컷뉴스</span>'
            f'<span class="pg"><em style="color:{"#fff" if dark else "#c8102e"}">{n:02d}</em> / {total:02d}</span></div>')


def _mag_foot(n, total, dark=False):
    col = "rgba(255,255,255,.7)" if dark else "#6b665c"
    nxt = "<span>다음 장 →</span>" if n < total else "<span></span>"
    return f'<div class="foot" style="color:{col}"><span>christian.nocutnews.co.kr</span>{nxt}</div>'


def mag_slide(sl, n, total, base):
    t = sl["type"]
    ph = _photo(sl, base)
    if t == "cover":
        img = f"""<div style="position:absolute;left:0;right:0;top:0;height:{sl.get('photo_h', 800)}px;background:url('{_uri(ph)}') {sl.get('photo_pos', 'center 30%')}/cover"></div>
<div style="position:absolute;left:0;right:0;top:0;height:220px;background:linear-gradient(rgba(0,0,0,.6),transparent)"></div>""" if ph else ""
        top_y = sl.get("photo_h", 800) if ph else 300
        body = f"""<div class="card">{img}{_mag_top(n, total, dark=bool(ph))}
<div style="position:absolute;left:80px;right:80px;top:{top_y + 56}px">
 <div class="kick">{sl.get('kicker', '')}</div>
 <h1 style="font-size:{sl.get('title_size', 92)}px;line-height:1.18">{sl['title']}</h1>
 <div style="margin-top:26px;font-size:34px;font-weight:600;color:#4a463f">{sl.get('sub', '')}</div>
</div>{_mag_foot(n, total)}</div>"""
        return _doc(MAG, body)

    if t == "text":
        num = sl.get("_auto_num", n)
        paras = "".join(f"<p>{x}</p>" for x in sl.get("body", []))
        if ph:
            h = sl.get("photo_h", 560)
            img = (f'<div style="position:absolute;left:0;right:0;top:0;height:{h}px;background:url(\'{_uri(ph)}\') {sl.get("photo_pos", "center")}/cover"></div>'
                   '<div style="position:absolute;left:0;right:0;top:0;height:200px;background:linear-gradient(rgba(0,0,0,.6),transparent)"></div>')
            numtag = f'<div style="position:absolute;left:80px;top:{h - 70}px;background:#c8102e;color:#fff;font-family:Batang;font-size:64px;padding:8px 26px 4px">{num:02d}</div>'
            body = f"""<div class="card">{img}{numtag}{_mag_top(n, total, dark=True)}
<div class="fit" style="position:absolute;left:80px;right:80px;top:{h + 70}px;bottom:120px;--fs:38px">
 <div class="kick">{sl.get('kicker', '')}</div><h2 style="font-size:68px">{sl['heading']}</h2>{paras}</div>{_mag_foot(n, total)}</div>"""
        else:
            body = f"""<div class="card"><div class="big" style="right:40px;top:150px">{num:02d}</div>{_mag_top(n, total)}
<div class="fit" style="position:absolute;left:80px;right:80px;top:260px;bottom:120px;display:flex;flex-direction:column;justify-content:center;--fs:42px">
 <div><div class="kick">{sl.get('kicker', '')}</div><h2>{sl['heading']}</h2>
 <div style="width:120px;height:3px;background:#161616;margin:44px 0 10px"></div>{paras}</div></div>{_mag_foot(n, total)}</div>"""
        return _doc(MAG, body)

    if t == "quote":
        body = f"""<div class="card">{_mag_top(n, total)}
<div style="position:absolute;left:62px;top:150px;font-family:Batang;font-size:340px;line-height:1;color:#c8102e">“</div>
<div class="fit" style="position:absolute;left:80px;right:80px;top:430px;bottom:330px;--fs:46px">
 <p style="font-family:Batang;line-height:1.62;color:#161616;margin:0">{sl['quote']}</p></div>
<div style="position:absolute;left:80px;right:80px;bottom:140px;padding-top:30px;border-top:2px solid #161616;font-size:34px;font-weight:800">
 <span style="color:#c8102e">―</span> {sl['name']}</div>{_mag_foot(n, total)}</div>"""
        return _doc(MAG, body)

    if t == "end":
        body = f"""<div class="card" style="background:#c8102e;color:#fff">{_mag_top(n, total, dark=True)}
<div style="position:absolute;left:80px;right:80px;top:380px">
 <h1 style="font-size:96px;line-height:1.2">{sl.get('title', '자세한 이야기는<br>기사 원문에서')}</h1>
 <div style="margin-top:70px;display:inline-block;border:3px solid #fff;padding:24px 40px;font-size:38px;font-weight:800">{sl.get('cta', '프로필 링크에서 기사 보기')} →</div>
</div>{_mag_foot(n, total, dark=True)}</div>"""
        return _doc(MAG, body)
    raise ValueError(t)


# ───────────────────────── poster ─────────────────────────
POS = """
.card{background:#fff4df;color:#123b2c}
.g{background:#0f3b2c;color:#fff4df}
.r{background:#d62f3a;color:#fff4df}
.top{position:absolute;left:84px;right:84px;top:70px;display:flex;justify-content:space-between;align-items:center;z-index:4;font-weight:800;font-size:26px}
.top .dot{display:inline-block;width:18px;height:18px;border-radius:50%;background:#d62f3a;margin-right:12px;vertical-align:-1px}
.g .top .dot,.r .top .dot{background:#f4c542}
.top .pg{font-family:'BlackHan';font-size:30px;background:#123b2c;color:#fff4df;border-radius:999px;padding:6px 20px}
.g .top .pg,.r .top .pg{background:#fff4df;color:#123b2c}
h1,h2{font-family:'BlackHan';font-weight:400;letter-spacing:-0.01em}
h2{font-size:84px;line-height:1.18}
y{color:#d62f3a}.g y,.r y{color:#f4c542}
hl{background:#f4c542;color:#123b2c;padding:0 10px;margin:0 -2px;box-decoration-break:clone;-webkit-box-decoration-break:clone}
.sticker{display:inline-block;background:#d62f3a;color:#fff;font-weight:900;font-size:30px;padding:10px 24px;border-radius:999px;transform:rotate(-3deg);margin-bottom:26px}
.g .sticker{background:#f4c542;color:#123b2c}
.fit p{line-height:1.68;font-weight:500;color:#2d4a3e;margin-top:24px}
.fit p b{font-weight:900;color:#123b2c}
.polar{position:absolute;background:#fff;padding:22px 22px 70px;box-shadow:0 18px 40px rgba(0,0,0,.22)}
.polar .ph{width:100%;height:100%}
.tape{position:absolute;width:170px;height:46px;background:rgba(244,197,66,.85);top:-20px;left:50%;margin-left:-85px;transform:rotate(-4deg)}
.foot{position:absolute;left:84px;right:84px;bottom:58px;display:flex;justify-content:space-between;font-size:22px;font-weight:700;opacity:.6}
"""


def _pos_top(n, total):
    return f'<div class="top"><span><i class="dot"></i>CBS 크리스천노컷뉴스</span><span class="pg">{n} / {total}</span></div>'


def _pos_foot(n, total):
    nxt = "<span>밀어서 보기 →</span>" if n < total else "<span></span>"
    return f'<div class="foot"><span>christian.nocutnews.co.kr</span>{nxt}</div>'


def _polar(ph, pos, left, top, w, h, rot):
    return (f'<div class="polar" style="left:{left}px;top:{top}px;width:{w}px;height:{h}px;transform:rotate({rot}deg)">'
            f'<div class="tape"></div><div class="ph" style="background:url(\'{_uri(ph)}\') {pos}/cover"></div></div>')


def pos_slide(sl, n, total, base):
    t = sl["type"]
    ph = _photo(sl, base)
    if t == "cover":
        pol = _polar(ph, sl.get("photo_pos", "center"), 110, 170, 860, 640, -2.5) if ph else ""
        body = f"""<div class="card g">{_pos_top(n, total)}{pol}
<div style="position:absolute;left:84px;right:84px;bottom:150px">
 <div class="sticker">{sl.get('kicker', '')}</div>
 <h1 style="font-size:{sl.get('title_size', 100)}px;line-height:1.12">{sl['title']}</h1>
 <div style="margin-top:22px;font-size:36px;font-weight:700;opacity:.9">{sl.get('sub', '')}</div>
</div>{_pos_foot(n, total)}</div>"""
        return _doc(POS, body)

    if t == "text":
        paras = "".join(f"<p>{x}</p>" for x in sl.get("body", []))
        if ph:
            h = sl.get("photo_h", 500)
            rot = 2 if sl.get("_auto_num", n) % 2 else -2
            pol = _polar(ph, sl.get("photo_pos", "center"), 120, 150, 840, h, rot)
            top = 150 + h + 110
        else:
            pol, top = "", 230
        body = f"""<div class="card">{_pos_top(n, total)}{pol}
<div class="fit" style="position:absolute;left:84px;right:84px;top:{top}px;bottom:120px;--fs:{38 if ph else 42}px;{'' if ph else 'display:flex;flex-direction:column;justify-content:center'}">
 <div><div class="sticker">{sl.get('kicker', '')}</div><h2 style="font-size:{72 if ph else 92}px">{sl['heading']}</h2>{paras}</div></div>{_pos_foot(n, total)}</div>"""
        return _doc(POS, body)

    if t == "quote":
        body = f"""<div class="card r">{_pos_top(n, total)}
<div class="fit" style="position:absolute;left:84px;right:84px;top:190px;bottom:120px;display:flex;flex-direction:column;justify-content:center;--fs:46px">
 <div style="position:relative;background:#fff4df;border-radius:48px;padding:56px 60px 64px">
  <div style="font-family:BlackHan;font-size:150px;line-height:.8;height:90px;color:#d62f3a">“</div>
  <p style="font-weight:800;line-height:1.58;color:#123b2c;margin:0">{sl['quote']}</p>
  <div style="position:absolute;left:110px;bottom:-56px;width:0;height:0;border-left:28px solid transparent;border-right:48px solid transparent;border-top:58px solid #fff4df"></div>
 </div>
 <div style="margin-top:90px;font-family:BlackHan;font-size:46px;line-height:1.3;color:#fff4df">{sl['name']}</div>
</div>{_pos_foot(n, total)}</div>"""
        return _doc(POS + ".r .fit p y{color:#d62f3a}", body)

    if t == "end":
        body = f"""<div class="card g">{_pos_top(n, total)}
<div style="position:absolute;left:0;right:0;top:640px;height:90px;background:#d62f3a"></div>
<div style="position:absolute;top:0;bottom:0;left:880px;width:90px;background:#d62f3a"></div>
<div style="position:absolute;left:84px;right:84px;top:250px">
 <h1 style="font-size:104px;line-height:1.14">{sl.get('title', '자세한 이야기는<br><y>기사 원문</y>에서')}</h1></div>
<div style="position:absolute;left:84px;top:830px;background:#f4c542;color:#123b2c;border-radius:999px;padding:26px 46px;font-size:40px;font-weight:900">{sl.get('cta', '프로필 링크에서 기사 보기')} →</div>
{_pos_foot(n, total)}</div>"""
        return _doc(POS, body)
    raise ValueError(t)


STYLES = {"magazine": mag_slide, "poster": pos_slide}
