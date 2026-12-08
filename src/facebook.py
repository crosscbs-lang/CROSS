"""Facebook 페이지 게시 (Graph API, graph.facebook.com).

필요: FB_PAGE_TOKEN (페이지 액세스 토큰, 권한 pages_manage_posts · pages_read_engagement)
선택: FB_PAGE_ID (없으면 토큰으로 자동 확인)
이미지는 공개 URL 이어야 함 → media_host.public_url() 사용
"""
import requests

from .common import env, log

GRAPH = "https://graph.facebook.com/" + (env("FB_API_VERSION") or env("IG_API_VERSION") or "v25.0")
_CACHE = {}


def enabled() -> bool:
    return bool((env("FB_PAGE_TOKEN") or "").strip())


def _token():
    # 복사할 때 따라붙기 쉬운 따옴표·쉼표·공백 제거
    return env("FB_PAGE_TOKEN", required=True).strip().strip(",").strip().strip('"').strip("'").strip()


def _req(method, path, data=None):
    payload = {**(data or {}), "access_token": _token()}
    if method == "GET":
        r = requests.get(f"{GRAPH}/{path}", params=payload, timeout=60)
    elif method == "DELETE":
        r = requests.delete(f"{GRAPH}/{path}", params=payload, timeout=60)
    else:
        r = requests.post(f"{GRAPH}/{path}", data=payload, timeout=120)
    js = r.json()
    if "error" in js:
        raise RuntimeError(f"FB {path} 오류: {js['error']}")
    return js


def page_id() -> str:
    val = (env("FB_PAGE_ID") or "").strip()
    if val:
        return val
    if "id" not in _CACHE:
        js = _req("GET", "me", {"fields": "id,name"})  # 페이지 토큰이면 페이지 자신이 나온다
        _CACHE["id"] = js["id"]
        log("페이스북 페이지 확인:", js.get("name"), js["id"])
    return _CACHE["id"]


def publish_photos(image_urls: list[str], message: str):
    """여러 장 사진 게시물(앨범형) 한 건으로 게시."""
    pid = page_id()
    media_ids = []
    for url in image_urls:
        js = _req("POST", f"{pid}/photos", {"url": url, "published": "false"})
        media_ids.append(js["id"])
    data = {"message": message}
    for i, mid in enumerate(media_ids):
        data[f"attached_media[{i}]"] = '{"media_fbid":"%s"}' % mid
    post_id = _req("POST", f"{pid}/feed", data)["id"]
    link = ""
    try:
        link = _req("GET", post_id, {"fields": "permalink_url"}).get("permalink_url", "")
    except Exception:  # noqa: BLE001
        pass
    link = link or f"https://www.facebook.com/{post_id}"
    log("페이스북 게시 완료:", link)
    return post_id, link


def share_link(link: str, message: str):
    """유튜브 영상 등 링크 공유 게시물 (페이스북이 영상 미리보기를 붙여 준다)."""
    post_id = _req("POST", f"{page_id()}/feed", {"link": link, "message": message})["id"]
    url = ""
    try:
        url = _req("GET", post_id, {"fields": "permalink_url"}).get("permalink_url", "")
    except Exception:  # noqa: BLE001
        pass
    url = url or f"https://www.facebook.com/{post_id}"
    log("페이스북 영상 공유 완료:", url)
    return post_id, url
