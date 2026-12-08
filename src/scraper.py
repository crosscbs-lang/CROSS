"""크리스천노컷뉴스 최신기사 목록 → 새 기사 감지 → 본문 파싱."""
import re
from dataclasses import dataclass, field, asdict

import requests
from bs4 import BeautifulSoup

from .common import UA, log

ARTICLE_ID_RE = re.compile(r"/news/(\d{6,})")


@dataclass
class Article:
    id: str
    url: str
    title: str
    subtitle: str = ""
    description: str = ""
    body: str = ""
    image_url: str = ""
    published: str = ""
    reporter: str = ""
    photo_credit: str = ""
    extra: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def _get(url: str) -> str:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def list_latest_ids(list_urls: list[str]) -> list[tuple[str, str]]:
    """목록 페이지에서 (기사ID, 제목) 을 최신순으로 반환."""
    found: dict[str, str] = {}
    for url in list_urls:
        html = _get(url)
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.find_all("a", href=True):
            m = ARTICLE_ID_RE.search(a["href"])
            if not m:
                continue
            aid = m.group(1)
            title = a.get_text(" ", strip=True)
            # 같은 기사에 사진 링크/제목 링크가 같이 있으므로 더 긴 텍스트를 채택
            if len(title) > len(found.get(aid, "")):
                found[aid] = title
    # 기사 ID 는 증가하는 숫자 → 큰 값이 최신
    return sorted(found.items(), key=lambda kv: int(kv[0]), reverse=True)


def _meta(soup, *names):
    for n in names:
        tag = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
        if tag and tag.get("content"):
            return tag["content"].strip()
    return ""


BODY_SELECTORS = ["#pnlContent", "div.viewbox #pnlContent", "div.viewbox", "article", "#articleBody"]


def fetch_article(aid: str, url_template: str) -> Article:
    url = url_template.format(id=aid)
    html = _get(url)
    soup = BeautifulSoup(html, "html.parser")

    title = _meta(soup, "og:title") or (soup.title.get_text(strip=True) if soup.title else "")
    title = re.sub(r"\s*[-|]\s*(노컷뉴스|크리스천노컷뉴스|CBS).*$", "", title).strip()
    desc = re.sub(r"^\[(앵커|기자)[^\]]*\]\s*", "", _meta(soup, "og:description", "description"))
    image = _meta(soup, "og:image")
    published = _meta(soup, "article:published_time", "meta-article:published_time")

    body_el = None
    for sel in BODY_SELECTORS:
        el = soup.select_one(sel)
        if el and len(el.get_text(strip=True)) > 80:
            body_el = el
            break
    body = ""
    photo_credit = ""
    photos, youtube = [], []
    scope = body_el or soup
    for img in scope.select("img"):
        src = img.get("data-src") or img.get("src") or ""
        if src.startswith("//"):
            src = "https:" + src
        if re.search(r"/newsroom/image/|/news/photo/", src) and src not in photos:
            photos.append(src)
    for m_ in re.finditer(r"(?:youtube\.com/embed/|youtu\.be/|youtube\.com/watch\?v=)([\w-]{11})", html):
        if m_.group(1) not in youtube:
            youtube.append(m_.group(1))
    # og:image 가 사이트 공통 로고면 본문 첫 사진을 대표 사진으로
    if photos and (not image or "/common/" in image or "sns_" in image):
        image = photos[0]
    elif not photos and image and ("/common/" in image or "sns_" in image):
        image = ""
    if body_el:
        # 사진 캡션 / 관련기사 / 광고 제거
        for junk in body_el.select("script, style, iframe, .fr-img-caption, figcaption, .relation, .ad, .banner"):
            if junk.name == "figcaption" and not photo_credit:
                photo_credit = junk.get_text(" ", strip=True)
            junk.decompose()
        text = body_el.get_text("\n", strip=True)
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        # 저작권 꼬리문구 제거
        lines = [ln for ln in lines if not re.search(r"무단\s*전재|재배포\s*금지|저작권자|copyright", ln, re.I)]
        # 방송 원고 표시([앵커], [기자] 등) 제거
        lines = [re.sub(r"^\[(앵커|기자|리포트|인터뷰|녹취|싱크|CG)[^\]]*\]\s*", "", ln) for ln in lines]
        lines = [ln for ln in lines if ln]
        body = "\n".join(lines)
    if len(body) < 100:
        body = desc

    # 기자명
    reporter = ""
    m = re.search(r"([가-힣]{2,4})\s*기자", soup.get_text(" ", strip=True)[:4000])
    if m:
        reporter = m.group(1)

    subtitle = ""
    h3 = soup.select_one(".h_info h3, .sub_tit, h3.subtitle")
    if h3:
        subtitle = h3.get_text(" ", strip=True)

    art = Article(
        id=aid, url=url, title=title, subtitle=subtitle, description=desc,
        body=body, image_url=image, published=published, reporter=reporter,
        photo_credit=photo_credit, extra={"photos": photos, "youtube": youtube},
    )
    log(f"기사 수집: {aid} {title[:40]} (본문 {len(body)}자)")
    return art


def download_image(url: str, dest) -> bool:
    if not url:
        return False
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
        r.raise_for_status()
        with open(dest, "wb") as f:
            f.write(r.content)
        return True
    except Exception as e:  # noqa: BLE001
        log("이미지 다운로드 실패:", url, e)
        return False
