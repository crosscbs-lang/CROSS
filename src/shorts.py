"""유튜브 쇼츠 → 인스타 릴스 연동.

채널 RSS(https://www.youtube.com/feeds/videos.xml?channel_id=...)로 새 영상을 찾고,
/shorts/<id> 주소가 리다이렉트 없이 열리면 쇼츠로 본다. 영상은 yt-dlp 로 내려받는다.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "ko-KR,ko;q=0.9"}
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}


def resolve_channel_id(sample_video: str) -> str:
    html = requests.get(f"https://www.youtube.com/watch?v={sample_video}", headers=UA, timeout=30).text
    m = re.search(r'"channelId":"(UC[\w-]{22})"', html) or re.search(r'channel_id=(UC[\w-]{22})', html)
    if not m:
        raise RuntimeError("채널 ID를 찾지 못했어요")
    return m.group(1)


def feed(channel_id: str, shorts_only: bool = True) -> list[dict]:
    """shorts_only: 채널의 쇼츠 전용 재생목록(UUSH...)만 본다."""
    q = f"playlist_id=UUSH{channel_id[2:]}" if shorts_only else f"channel_id={channel_id}"
    r = requests.get(f"https://www.youtube.com/feeds/videos.xml?{q}", headers=UA, timeout=30)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", namespaces=NS)
        link = e.find("a:link", NS)
        g = e.find("media:group", NS)
        out.append({
            "id": vid,
            "title": e.findtext("a:title", namespaces=NS) or "",
            "published": e.findtext("a:published", namespaces=NS) or "",
            "link": link.get("href") if link is not None else "",
            "description": (g.findtext("media:description", namespaces=NS) if g is not None else "") or "",
        })
    return out


def info(vid: str) -> dict:
    """피드에 없는(오래된) 영상의 제목·설명을 영상 페이지에서 가져온다."""
    html = requests.get(f"https://www.youtube.com/watch?v={vid}", headers=UA, timeout=30).text
    import json
    def grab(key):
        m = re.search(r'"' + key + r'":"((?:[^"\\]|\\.)*)"', html)
        return json.loads('"' + m.group(1) + '"') if m else ""
    title = grab("title") or vid
    return {"id": vid, "title": title, "published": "", "link": f"https://www.youtube.com/shorts/{vid}",
            "description": grab("shortDescription")}


def is_short(vid: str, link: str = "") -> bool:
    if "/shorts/" in link:
        return True
    try:
        r = requests.head(f"https://www.youtube.com/shorts/{vid}", headers=UA, timeout=20, allow_redirects=False)
        return r.status_code == 200
    except requests.RequestException:
        return False


def download(vid: str, out_dir: Path, cookiefile: str | None = None, max_height: int = 1920,
             full_url: bool = False) -> Path:
    import yt_dlp
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        "outtmpl": str(out_dir / "short.%(ext)s"),
        "format": f"bv*[ext=mp4][vcodec^=avc1][height<={max_height}]+ba[ext=m4a]/b[ext=mp4][height<={max_height}]/bv*[height<={max_height}]+ba/b",
        "merge_output_format": "mp4",
        "quiet": True, "no_warnings": True, "noplaylist": True,
    }
    if cookiefile:
        opts["cookiefile"] = cookiefile
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([f"https://www.youtube.com/watch?v={vid}" if full_url else f"https://www.youtube.com/shorts/{vid}"])
    p = out_dir / "short.mp4"
    if not p.exists():
        cands = sorted(out_dir.glob("short.*"))
        if not cands:
            raise RuntimeError("영상 파일이 만들어지지 않았어요")
        p = cands[0]
    return p
