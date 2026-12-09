"""Instagram 게시 (Instagram API with Instagram Login, graph.instagram.com).

필요 권한: instagram_business_basic, instagram_business_content_publish
계정: 프로페셔널(비즈니스/크리에이터) 계정
미디어는 공개 URL 이어야 함 → media_host.public_url() 사용
"""
import time

import requests

from .common import env, log

# 새 Meta 앱은 'Instagram API (통합 로그인)' → graph.facebook.com + 시스템 사용자 토큰(만료 없음).
# 예전 'Instagram 로그인' 방식 토큰(IG..., 60일)을 쓰면 IG_GRAPH_HOST=graph.instagram.com 으로 지정.
GRAPH_HOST = env("IG_GRAPH_HOST") or "graph.facebook.com"
GRAPH = f"https://{GRAPH_HOST}/" + (env("IG_API_VERSION") or "v25.0")


def needs_refresh() -> bool:
    """60일 만료 토큰(Instagram 로그인 방식)만 주기적 연장이 필요하다."""
    return GRAPH_HOST == "graph.instagram.com"


def _page_token():
    v = (env("FB_PAGE_TOKEN") or "").strip().strip(",").strip().strip('"').strip("'").strip()
    return v if GRAPH_HOST == "graph.facebook.com" else ""


def _token():
    # 페이지 토큰(시스템 사용자, 만료 없음)이 있으면 인스타 게시에도 그대로 쓴다
    return _page_token() or env("IG_ACCESS_TOKEN", required=True)


_IG_ID_CACHE = {}


def _ig_id():
    """IG_USER_ID 가 없으면 토큰에 연결된 인스타 계정 ID 를 자동으로 찾는다."""
    val = env("IG_USER_ID")
    if val:
        return val
    if "id" not in _IG_ID_CACHE:
        if GRAPH_HOST == "graph.instagram.com":
            js = _get("me", {"fields": "user_id,username"})
            _IG_ID_CACHE["id"] = str(js.get("user_id") or js["id"])
        elif _page_token():
            js = _get("me", {"fields": "instagram_business_account"})
            if not js.get("instagram_business_account"):
                raise RuntimeError(f"페이스북 페이지에 연결된 인스타 계정이 없습니다: {js}")
            _IG_ID_CACHE["id"] = str(js["instagram_business_account"]["id"])
        else:
            js = _get("me/assigned_instagram_accounts")
            accounts = js.get("data", [])
            if not accounts:
                raise RuntimeError(f"토큰에 연결된 인스타 계정을 찾지 못했습니다: {js}")
            _IG_ID_CACHE["id"] = str(accounts[0].get("id") or accounts[0].get("instagram_account_id"))
        log("인스타 계정 ID 자동 확인:", _IG_ID_CACHE["id"])
    return _IG_ID_CACHE["id"]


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


def publish_reel(video_url: str, caption: str, cover_url: str | None = None, thumb_offset_ms: int | None = None):
    """cover_url(이미지)가 있으면 그걸 표지로, 없으면 thumb_offset_ms 시점 장면을 표지로 쓴다."""
    data = {"media_type": "REELS", "video_url": video_url, "caption": caption, "share_to_feed": "true"}
    if cover_url:
        data["cover_url"] = cover_url
    elif thumb_offset_ms is not None:
        data["thumb_offset"] = str(int(thumb_offset_ms))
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
