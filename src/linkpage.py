"""인스타 프로필 링크용 페이지 (GitHub Pages index.html).
최근 게시한 카드뉴스마다 썸네일 + [기사 보기] [풀영상] 버튼을 보여 준다."""
import html
import re
from pathlib import Path

from src.common import load_state

ARTICLE_RE = re.compile(r"https://christian\.nocutnews\.co\.kr/news/\d+")
YT_RE = re.compile(r"https://(?:youtu\.be/|www\.youtube\.com/watch\?v=)[\w-]{11}")


def _entries(st, limit=30):
    out = []
    for it in st.get("items", {}).values():
        if it.get("status") != "published" or not it.get("cards"):
            continue
        cap = it.get("caption", "")
        art = (it.get("article") or {}).get("url") or (ARTICLE_RE.search(cap).group(0) if ARTICLE_RE.search(cap) else "")
        yt = YT_RE.search(cap)
        out.append({
            "title": (it.get("article") or {}).get("title") or "",
            "thumb": it["cards"][0],
            "article": art,
            "video": yt.group(0) if yt else "",
            "date": (it.get("published_at") or "")[:10],
        })
    out.sort(key=lambda x: x["date"], reverse=True)
    return out[:limit]


def build(out_path: str):
    st = load_state()
    rows = []
    for e in _entries(st):
        btns = ""
        if e["article"]:
            btns += f'<a class="b y" href="{html.escape(e["article"])}">기사 보기</a>'
        if e["video"]:
            btns += f'<a class="b" href="{html.escape(e["video"])}">▶ 풀영상</a>'
        rows.append(f'''<div class="it"><img src="{html.escape(e["thumb"])}" alt="">
<div class="tx"><div class="d">{e["date"]}</div><div class="t">{html.escape(e["title"])}</div><div class="bs">{btns}</div></div></div>''')
    page = f'''<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CBS 크리스천노컷뉴스 · 카드뉴스 기사 모음</title>
<style>
body{{margin:0;background:#141c48;color:#fff;font-family:-apple-system,'Apple SD Gothic Neo','Noto Sans KR',sans-serif;word-break:keep-all}}
.w{{max-width:560px;margin:auto;padding:28px 18px 60px}}
h1{{font-size:22px;margin:0 0 4px}} .s{{opacity:.7;font-size:14px;margin-bottom:22px}}
.top{{display:flex;gap:8px;margin-bottom:22px;flex-wrap:wrap}}
.top a{{flex:1;min-width:140px;text-align:center;background:#ffd23f;color:#141c48;font-weight:800;padding:12px;border-radius:12px;text-decoration:none;font-size:14px}}
.it{{display:flex;gap:14px;background:rgba(255,255,255,.07);border-radius:16px;padding:12px;margin-bottom:12px}}
.it img{{width:96px;height:120px;object-fit:cover;border-radius:10px;flex:none}}
.d{{font-size:12px;opacity:.6}} .t{{font-weight:700;font-size:15px;line-height:1.4;margin:4px 0 10px}}
.bs{{display:flex;gap:6px;flex-wrap:wrap}}
.b{{font-size:13px;font-weight:700;padding:7px 12px;border-radius:999px;background:rgba(255,255,255,.14);color:#fff;text-decoration:none}}
.b.y{{background:#ffd23f;color:#141c48}}
</style></head><body><div class="w">
<h1>CBS 크리스천노컷뉴스</h1><div class="s">카드뉴스로 본 기사, 원문과 풀영상은 여기에서</div>
<div class="top"><a href="https://christian.nocutnews.co.kr/">크리스천노컷뉴스 홈</a><a href="https://www.youtube.com/@TheCBSCROSS">유튜브 채널</a></div>
{"".join(rows) or '<div class="s">곧 카드뉴스가 올라옵니다.</div>'}
</div></body></html>'''
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(page, encoding="utf-8")


if __name__ == "__main__":
    import sys
    build(sys.argv[1] if len(sys.argv) > 1 else "_site/index.html")
