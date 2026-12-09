"""텔레그램으로 미리보기 전송 + 승인 버튼 처리 (getUpdates 폴링 방식이라 서버 불필요)."""
import json
from pathlib import Path

import requests

from .common import env, log

API = "https://api.telegram.org/bot{token}/{method}"


def _call(method, data=None, files=None):
    token = env("TELEGRAM_BOT_TOKEN", required=True)
    r = requests.post(API.format(token=token, method=method), data=data, files=files, timeout=120)
    js = r.json()
    if not js.get("ok"):
        raise RuntimeError(f"Telegram {method} 실패: {js}")
    return js["result"]


def chat_id():
    # Secrets 에 붙여넣을 때 섞인 공백·줄바꿈 제거 (그대로 두면 승인 버튼/답장을 다른 방으로 보고 무시함)
    return env("TELEGRAM_CHAT_ID", required=True).strip()


def send_text(text, reply_markup=None, reply_to=None):
    data = {"chat_id": chat_id(), "text": text[:4096], "disable_web_page_preview": "true"}
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)
    if reply_to:
        data["reply_to_message_id"] = reply_to
    return _call("sendMessage", data)


def send_album(image_paths: list[Path], caption: str = ""):
    media, files = [], {}
    for i, p in enumerate(image_paths[:10]):
        key = f"f{i}"
        files[key] = open(p, "rb")
        item = {"type": "photo", "media": f"attach://{key}"}
        if i == 0 and caption:
            item["caption"] = caption[:1024]
        media.append(item)
    try:
        return _call("sendMediaGroup", {"chat_id": chat_id(), "media": json.dumps(media)}, files)
    finally:
        for f in files.values():
            f.close()


def send_video(path: Path, caption=""):
    with open(path, "rb") as f:
        return _call("sendVideo", {"chat_id": chat_id(), "caption": caption[:1024],
                                   "supports_streaming": "true"}, {"video": f})


def approval_keyboard(aid: str, has_reel: bool, has_cards: bool = True):
    if not has_cards:
        return {"inline_keyboard": [[{"text": "🎬 인스타 릴스 게시", "callback_data": f"pub:{aid}:reel"}],
                                    [{"text": "🗑 건너뛰기", "callback_data": f"skip:{aid}"}]]}
    rows = [[{"text": "✅ 카드뉴스 게시", "callback_data": f"pub:{aid}:cards"}]]
    if has_reel:
        rows[0].append({"text": "🎬 릴스 게시", "callback_data": f"pub:{aid}:reel"})
        rows.append([{"text": "🚀 둘 다 게시", "callback_data": f"pub:{aid}:both"}])
    rows.append([{"text": "🗑 건너뛰기", "callback_data": f"skip:{aid}"}])
    return {"inline_keyboard": rows}


def send_preview(item: dict, card_paths, reel_path):
    art = item["article"]
    if item.get("source") == "manual" and not card_paths:
        head = f"🎬 직접 만든 릴스\n\n{art['title']}"
    elif item.get("source") == "manual":
        head = f"🖼 직접 만든 카드뉴스 ({len(card_paths)}장)\n\n{art['title']}"
    else:
        head = f"🆕 새 기사 카드뉴스 초안\n\n{art['title']}\n{art['url']}"
    if card_paths:
        send_album(card_paths, caption=head)
    if reel_path:
        send_video(reel_path, caption="릴스 초안" if card_paths else head)
    msg = send_text(
        "📝 캡션 초안\n\n" + item["caption"]
        + "\n\n───\n✏️ 캡션을 고치려면 이 메시지에 '답장'으로 새 캡션 전체를 보내세요."
        + "\n버튼을 누르면 다음 실행 때(최대 약 10분) 인스타그램에 게시됩니다.",
        reply_markup=approval_keyboard(item["id"], bool(reel_path), bool(card_paths)),
    )
    return msg["message_id"]


def get_updates(offset: int):
    return _call("getUpdates", {"offset": offset, "timeout": 0,
                                "allowed_updates": json.dumps(["message", "callback_query"])})


def answer_callback(cb_id, text):
    try:
        _call("answerCallbackQuery", {"callback_query_id": cb_id, "text": text[:190]})
    except Exception as e:  # noqa: BLE001  (오래된 콜백은 응답 불가 → 무시)
        log("answerCallbackQuery 무시:", e)


def edit_markup_done(message_id, label):
    try:
        _call("editMessageReplyMarkup", {
            "chat_id": chat_id(), "message_id": message_id,
            "reply_markup": json.dumps({"inline_keyboard": [[{"text": label, "callback_data": "noop"}]]}),
        })
    except Exception as e:  # noqa: BLE001
        log("버튼 갱신 실패:", e)


def download_file(file_id: str, dest: Path, max_bytes: int = 20 * 1024 * 1024) -> Path:
    """사용자가 보낸 영상/파일을 내려받는다 (Bot API 한도 20MB)."""
    info = _call("getFile", {"file_id": file_id})
    if info.get("file_size", 0) > max_bytes:
        raise ValueError("too_big")
    token = env("TELEGRAM_BOT_TOKEN", required=True)
    url = f"https://api.telegram.org/file/bot{token}/{info['file_path']}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    return dest
