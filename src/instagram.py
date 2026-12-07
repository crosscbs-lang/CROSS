"""Instagram 게시 (Instagram API with Instagram Login, graph.instagram.com).

필요 권한: instagram_business_basic, instagram_business_content_publish
계정: 프로페셔널(비즈니스/크리에이터) 계정
미디어는 공개 URL 이어야 함 → media_host.public_url() 사용
"""
import time

import requests

from .common import env, log

GRAPH = "https://graph.instagram.com/" + (env("IG_API_VERSION") or "v25.0")


def _token():
    return env("IG_ACCESS_TOKEN", required=True)


def _ig_id():
    return env("IG_USER_ID", required=True)


def _post(path, data):
    data = {**data, "access_token": _token()}
    r = requests.post(f"{GRAPH}/{path}", data=data, timeout=120)
    js = r.json()
    if "error" in js:
        raise RuntimeError(f"IG {path} 오류: {js['error']}")
    return js


def _get(path, params=None):
    params = {**(params or {}), "access_token": _token()}
    r = requests.get(f"{GRAPH}/{path}", params=params, timeout=60)
    js = r.json()
    if "error" in js:
        raise RuntimeError(f"IG {path} 오류: {js['error']}")
    return js


def _wait_ready(container_id, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = _get(container_id, {"fields": "status_code,status"})
        code = st.get("status_code")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"컨테이너 {container_id} 처리 실패: {st}")
        time.sleep(5)
    raise TimeoutError(f"컨테이너 {container_id} 처리 시간 초과")


def _publish(creation_id):
    js = _post(f"{_ig_id()}/media_publish", {"creation_id": creation_id})
    media_id = js["id"]
    link = _get(media_id, {"fields": "permalink"}).get("permalink", "")
    return media_id, link


def publish_carousel(image_urls: list[str], caption: str):
    children = []
    for url in image_urls[:10]:
        js = _post(f"{_ig_id()}/media", {"image_url": url, "is_carousel_item": "true"})
        children.append(js["id"])
    for c in children:
        _wait_ready(c)
    parent = _post(f"{_ig_id()}/media", {
        "media_type": "CAROUSEL", "children": ",".join(children), "caption": caption,
    })["id"]
    _wait_ready(parent)
    mid, link = _publish(parent)
    log("카드뉴스 게시 완료:", link)
    return mid, link


def publish_reel(video_url: str, caption: str, cover_url: str | None = None):
    data = {"media_type": "REELS", "video_url": video_url, "caption": caption, "share_to_feed": "true"}
    if cover_url:
        data["cover_url"] = cover_url
    cid = _post(f"{_ig_id()}/media", data)["id"]
    _wait_ready(cid, timeout=600)
    mid, link = _publish(cid)
    log("릴스 게시 완료:", link)
    return mid, link


def refresh_token() -> str:
    """장기 토큰(60일) 연장. 발급 후 24시간 이상 지난 토큰만 가능."""
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": _token()}, timeout=30)
    js = r.json()
    if "access_token" not in js:
        raise RuntimeError(f"토큰 갱신 실패: {js}")
    return js["access_token"]
