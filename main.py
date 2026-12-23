"""CBS 크리스천노컷뉴스 → 인스타그램 카드뉴스/릴스 자동화

사용법
  python main.py run                # (GitHub Actions 가 10분마다 실행) 승인 처리 → 게시 → manual/ 확인
  python main.py article 6578013    # 특정 기사로 초안을 만들어 텔레그램에 전송 (수동 테스트)
  python main.py local 6578013      # 텔레그램/인스타 없이 media/ 에 결과물만 생성
  python main.py digest             # 매일 아침: 아직 안 만든 최신 기사 2~3건 카드뉴스 초안 생성
  python main.py check              # 게시 없이 인스타·페이스북 연결 점검 (Run workflow 에 check 입력)
  python main.py manual             # manual/ 폴더의 직접 만든 카드 묶음만 확인해 텔레그램 승인 요청

직접 만든 카드 게시 (manual/)
  manual/<폴더이름>/ 에 카드 이미지(png/jpg, 2~10장, 파일 이름 순서대로)와 caption.txt 를 넣으면
  다음 실행 때 텔레그램 승인 요청이 가고, [카드뉴스 게시] 를 누르면 그대로 캐러셀로 게시된다.
  caption.txt 내용은 수정 없이 그대로 캡션으로 쓰인다. (선택) title.txt 첫 줄 = 텔레그램 미리보기 제목
"""
import os
import hashlib
import re
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import requests
from PIL import Image, ImageChops

from src import facebook, instagram, telegram_bot as tg
from src.common import MEDIA_DIR, ROOT, env, load_config, load_state, log, save_state
from src.media_host import public_url
from src.render_cards import render_all
from src.render_reels import build_reel
from src.scraper import download_image, fetch_article, list_latest_ids
from src.summarizer import build_caption, summarize

NOW = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")  # noqa: E731


# ------------------------------------------------------------------ 생성

def generate(aid: str, cfg: dict) -> dict:
    art = fetch_article(aid, cfg["source"]["article_url_template"])
    out = MEDIA_DIR / aid
    out.mkdir(parents=True, exist_ok=True)
    photo = out / "photo.jpg"
    if not download_image(art.image_url, photo):
        photo = None
    summary = summarize(art, cfg)
    cards = render_all(summary, art, cfg["brand"], photo, out)
    reel = None
    try:
        reel = build_reel(summary, art, cfg["brand"], photo, out, cfg)
    except Exception as e:  # noqa: BLE001
        log("릴스 생성 실패(카드뉴스만 진행):", e)
    shutil.rmtree(out / "_reel_frames", ignore_errors=True)
    return {
        "id": aid,
        "status": "pending",
        "created_at": NOW(),
        "article": art.to_dict(),
        "summary": summary,
        "caption": build_caption(summary, art, cfg),
        "cards": [str(p.relative_to(ROOT)) for p in cards],
        "reel": str(reel.relative_to(ROOT)) if reel else None,
    }


def check_new_articles(st: dict, cfg: dict):
    src = cfg["source"]
    latest = list_latest_ids(src["list_urls"])
    if not latest:
        log("목록에서 기사를 찾지 못했습니다 (사이트 구조 변경 여부 확인 필요).")
        return
    seen = set(st["seen_ids"])

    if not st["bootstrapped"]:
        # 첫 실행: 과거 기사로 도배되지 않도록 모두 '본 것'으로 처리하고 가장 최신 1건만 시연용으로 생성
        st["seen_ids"].extend(a for a, _ in latest[1:] if a not in seen)
        st["bootstrapped"] = True
        seen = set(st["seen_ids"])
        log(f"초기화: 기존 기사 {len(latest) - 1}건을 건너뜀")

    new = [(a, t) for a, t in latest if a not in seen]
    new.reverse()  # 오래된 것부터
    made = 0
    for aid, title in new:
        st["seen_ids"].append(aid)
        if any(k in title for k in src["exclude_title_keywords"]):
            log("제외 키워드로 건너뜀:", title)
            continue
        if made >= src["max_new_per_run"]:
            st["seen_ids"].remove(aid)  # 다음 실행에서 처리
            continue
        try:
            item = generate(aid, cfg)
            item["tg_msg_id"] = tg.send_preview(
                item, [ROOT / p for p in item["cards"]], ROOT / item["reel"] if item["reel"] else None)
            st["items"][aid] = item
            made += 1
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            try:
                tg.send_text(f"⚠️ 기사 {aid} 초안 생성 실패: {e}")
            except Exception:  # noqa: BLE001
                pass
        save_state(st)


INBOX_DIR = ROOT / "inbox"


REPORT_SIGNOFF = re.compile(r"CBS\s*뉴스\s*[가-힣]{2,4}\s*(?:입니다|기자입니다)")


def is_report(art) -> bool:
    """기자가 'CBS뉴스 OOO입니다' 로 마무리하는 긴 영상 리포트인지 (단신 제외)."""
    return bool(REPORT_SIGNOFF.search(art.body[-300:])) or (
        art.description.startswith("[앵커]") and len(art.body) > 900)


def collect(aid: str, cfg: dict, art=None) -> dict:
    """AI 키 없이 기사 원문·대표사진만 inbox/<id>/ 에 저장 (카드 문구·디자인은 Claude 가 manual/ 로 만든다)."""
    art = art or fetch_article(aid, cfg["source"]["article_url_template"])
    out = INBOX_DIR / aid
    out.mkdir(parents=True, exist_ok=True)
    photo = out / "photo.jpg"
    if not download_image(art.image_url, photo):
        photo.unlink(missing_ok=True)
    for i, u in enumerate(art.extra.get("photos", [])[:4], 1):  # 본문 사진 (카드 배경 후보)
        if not download_image(u, out / f"photo{i}.jpg"):
            (out / f"photo{i}.jpg").unlink(missing_ok=True)
    import json as _json
    (out / "article.json").write_text(_json.dumps(art.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": aid, "status": "collected", "created_at": NOW(), "article": art.to_dict(), "cards": []}


# ------------------------------------------------------------------ 매일 아침 묶음 생성 (digest)

def daily_digest(st: dict, cfg: dict):
    """매일 정해진 시각(기본 오전 8시대 KST)에 최신기사 목록에서 아직 초안을 만들지 않은 기사를
    최신순으로 골라 카드뉴스 초안을 만든다. 최소 digest_min 건(기본 2), 최대 digest_max 건(기본 3)."""
    src = cfg["source"]
    dmin = int(src.get("digest_min", 2))
    dmax = int(src.get("digest_max", 3))
    latest = list_latest_ids(src["list_urls"])
    if not latest:
        log("목록에서 기사를 찾지 못했습니다 (사이트 구조 변경 여부 확인 필요).")
        tg.send_text("⚠️ 아침 카드뉴스: 최신기사 목록을 읽지 못했습니다. 사이트 구조를 확인해 주세요.")
        return
    # Anthropic API 키가 없으면 기사만 수집해 두고, 카드 제작은 Claude(예약 작업)가 manual/ 로 올린다
    collect_only = not env("ANTHROPIC_API_KEY")
    fails = st.setdefault("gen_fail", {})
    candidates = []
    for aid, title in latest:  # 최신순
        if aid in st["items"]:
            continue  # 이미 초안을 만든 기사
        if any(k in title for k in src["exclude_title_keywords"]):
            continue
        if fails.get(aid, 0) >= 2:
            continue  # 두 번 실패한 기사는 건너뜀
        candidates.append((aid, title))

    # 무료 모드: 기자 리포트(CBS뉴스 OOO입니다)를 우선 고르고, 모자랄 때만 단신으로 채운다
    prefetched = {}
    if collect_only:
        reports, briefs = [], []
        for aid, title in candidates[:15]:
            try:
                art = fetch_article(aid, src["article_url_template"])
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                continue
            prefetched[aid] = art
            (reports if is_report(art) else briefs).append((aid, title))
            if len(reports) >= dmax:
                break
        log(f"리포트 {len(reports)}건, 단신 {len(briefs)}건")
        candidates = reports + briefs[:max(0, dmin - len(reports))]

    made = []
    for aid, title in candidates:
        if len(made) >= dmax:
            break
        try:
            if collect_only:
                item = collect(aid, cfg, prefetched.get(aid))
            else:
                item = generate(aid, cfg)
                item["tg_msg_id"] = tg.send_preview(
                    item, [ROOT / p for p in item["cards"]], ROOT / item["reel"] if item["reel"] else None)
            st["items"][aid] = item
            if aid not in st["seen_ids"]:
                st["seen_ids"].append(aid)
            made.append(title)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            fails[aid] = fails.get(aid, 0) + 1
            try:
                tg.send_text(f"⚠️ 기사 {aid} 초안 생성 실패: {e}")
            except Exception:  # noqa: BLE001
                pass
        save_state(st)

    if collect_only:
        summary = f"📥 오늘 카드뉴스로 만들 기사 {len(made)}건을 골랐어요. 곧 카드 초안이 도착합니다." + (
            "".join(f"\n· {t[:40]}" for t in made) if made else "")
        if len(made) < dmin:
            summary += f"\n(목표 {dmin}건보다 적습니다. 새로 올라온 기사가 부족했어요.)"
        tg.send_text(summary)
        log(summary.replace("\n", " / "))
        return
    summary = f"☀️ 오늘 아침 카드뉴스 초안 {len(made)}건" + ("".join(f"\n· {t[:40]}" for t in made) if made else "")
    if len(made) < dmin:
        summary += f"\n(목표 {dmin}건보다 적습니다. 새로 올라온 기사가 부족했어요.)"
    tg.send_text(summary)
    log(summary.replace("\n", " / "))


# ------------------------------------------------------------------ 직접 만든 카드 (manual/)

MANUAL_DIR = ROOT / "manual"
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def manual_id(folder_name: str) -> str:
    # 텔레그램 버튼 데이터(64바이트 제한)에 안전한 짧은 ASCII ID
    return "m" + hashlib.sha1(folder_name.encode("utf-8")).hexdigest()[:10]


def prepare_manual(folder: Path) -> dict | None:
    imgs = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMG_EXT)
    reel_src = folder / "reel.mp4"   # (선택) 직접 만든 릴스 영상. 있으면 카드 없이 릴스만 올려도 된다
    cap_file = folder / "caption.txt"
    if not (imgs or reel_src.exists()) or not cap_file.exists():
        return None
    if imgs and not 2 <= len(imgs) <= 10:
        raise ValueError(f"카드는 2~10장이어야 합니다 (현재 {len(imgs)}장)")
    caption = cap_file.read_text(encoding="utf-8-sig").strip()
    if len(caption) > 2200:
        raise ValueError(f"캡션이 너무 깁니다 ({len(caption)}자, 인스타 한도 2200자)")
    title_file = folder / "title.txt"
    title = (title_file.read_text(encoding="utf-8-sig").strip().splitlines() or [""])[0] if title_file.exists() else ""
    mid = manual_id(folder.name)
    out = MEDIA_DIR / mid
    out.mkdir(parents=True, exist_ok=True)
    cards = []
    for i, src in enumerate(imgs, 1):
        dst = out / f"card_{i:02d}.jpg"
        # Instagram API 는 JPEG 만 받으므로 변환 (투명 영역은 흰 배경)
        im = Image.open(src)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[3])
            im = bg
        im.convert("RGB").save(dst, "JPEG", quality=92, optimize=True)
        cards.append(str(dst.relative_to(ROOT)))
    reel = None
    if reel_src.exists():
        shutil.copy2(reel_src, out / "reel.mp4")
        reel = str((out / "reel.mp4").relative_to(ROOT))
    thumb_file = folder / "reel_thumb_ms.txt"   # (선택) 릴스 표지로 쓸 장면 시점(밀리초)
    thumb_ms = int(thumb_file.read_text().strip()) if thumb_file.exists() else None
    return {
        "id": mid,
        "source": "manual",
        "manual_folder": folder.name,
        "status": "pending",
        "created_at": NOW(),
        "article": {"title": title or folder.name, "url": ""},
        "caption": caption,
        "cards": cards,
        "reel": reel,
        **({"thumb_offset_ms": thumb_ms} if thumb_ms is not None else {}),
    }


def check_manual(st: dict):
    if not MANUAL_DIR.is_dir():
        return
    for folder in sorted(p for p in MANUAL_DIR.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        mid = manual_id(folder.name)
        if mid in st["items"]:
            continue  # 이미 승인 요청을 보낸 묶음
        try:
            item = prepare_manual(folder)
            if not item:
                continue
            item["tg_msg_id"] = tg.send_preview(item, [ROOT / p for p in item["cards"]],
                                                ROOT / item["reel"] if item.get("reel") else None)
            st["items"][mid] = item
            log(f"직접 만든 카드 승인 요청: {folder.name} ({len(item['cards'])}장, 릴스 {'있음' if item.get('reel') else '없음'})")
        except ValueError as e:  # 내용 문제(장수·캡션 길이) → 실패로 기록하고 알림
            traceback.print_exc()
            st["items"][mid] = {"id": mid, "source": "manual", "manual_folder": folder.name,
                                "status": "failed", "created_at": NOW(), "error": str(e),
                                "article": {"title": folder.name, "url": ""}, "cards": []}
            try:
                tg.send_text(f"⚠️ manual/{folder.name} 처리 실패: {e}\n"
                             f"폴더 이름을 바꿔 다시 올리면 새로 처리합니다.")
            except Exception:  # noqa: BLE001
                pass
        except Exception as e:  # noqa: BLE001  텔레그램 미설정·일시 오류 → 기록하지 않고 다음 실행에서 재시도
            traceback.print_exc()
            log(f"manual/{folder.name} 승인 요청 실패(다음 실행에서 재시도): {e}")
            shutil.rmtree(MEDIA_DIR / mid, ignore_errors=True)
        save_state(st)


# ------------------------------------------------------------------ 승인 처리

def process_telegram(st: dict):
    my_chat = str(tg.chat_id())
    updates = tg.get_updates(st["tg_offset"])
    if updates:
        log(f"텔레그램 업데이트 {len(updates)}건 처리")
    for u in updates:
        st["tg_offset"] = u["update_id"] + 1
        cb = u.get("callback_query")
        if cb:
            if str(cb["message"]["chat"]["id"]) != my_chat:
                log("다른 채팅방의 버튼 입력 무시:", cb["message"]["chat"]["id"])
                continue
            data = cb.get("data", "")
            parts = data.split(":")
            item = st["items"].get(parts[1]) if len(parts) > 1 else None
            if not item:
                tg.answer_callback(cb["id"], "이미 처리되었거나 찾을 수 없는 항목입니다.")
                continue
            if item["status"] in ("published", "skipped", "collected", "done"):
                tg.answer_callback(cb["id"], "이 초안은 더 이상 사용하지 않아요. 새 카드 초안을 기다려 주세요."
                                   if item["status"] in ("collected", "done") else f"이미 처리됨: {item['status']}")
                continue
            if parts[0] == "skip":
                item["status"] = "skipped"
                tg.answer_callback(cb["id"], "건너뜀 처리했습니다.")
                tg.edit_markup_done(cb["message"]["message_id"], "🗑 건너뜀")
            elif parts[0] == "pub" and item.get("source") == "short" and not item.get("reel"):
                tg.answer_callback(cb["id"], "먼저 쇼츠 영상 파일을 답장으로 보내 주세요.")
                continue
            elif parts[0] == "pub":
                item["requested"] = parts[2]
                item["status"] = "queued"
                item["approved_by"] = cb["from"].get("username") or cb["from"].get("first_name")
                tg.answer_callback(cb["id"], "승인! 곧 인스타그램에 게시합니다.")
                tg.edit_markup_done(cb["message"]["message_id"], "⏳ 게시 대기 중")
            continue

        msg = u.get("message")
        if msg and str(msg["chat"]["id"]) == my_chat and msg.get("reply_to_message") and not msg.get("text"):
            rid = msg["reply_to_message"]["message_id"]
            for item in list(st["items"].values()):
                if item.get("source") == "short" and rid in (item.get("ask_msg_id"), item.get("tg_msg_id")) \
                        and item["status"] in ("awaiting_video", "pending"):
                    try:
                        shorts_receive_video(st, item, msg)
                    except Exception as e:  # noqa: BLE001
                        traceback.print_exc()
                        tg.send_text(f"⚠️ 영상 처리 실패: {e}", reply_to=msg["message_id"])
            continue
        if msg and str(msg["chat"]["id"]) == my_chat and msg.get("reply_to_message") and msg.get("text"):
            rid = msg["reply_to_message"]["message_id"]
            for item in st["items"].values():
                if item.get("tg_msg_id") == rid and item["status"] in ("pending", "queued"):
                    item["caption"] = msg["text"]
                    tg.send_text("✏️ 캡션을 수정했습니다. 위 버튼으로 게시하세요.", reply_to=msg["message_id"])
    save_state(st)


def _url_ready(url) -> bool:
    try:
        return requests.head(url, timeout=15, allow_redirects=True).status_code == 200
    except Exception:  # noqa: BLE001
        return False


def fb_video_due_time() -> str:
    """오늘 저녁 7시(KST). 이미 지났으면 3시간 뒤."""
    from datetime import timedelta
    kst = timezone(timedelta(hours=9))
    now = datetime.now(kst)
    due = now.replace(hour=19, minute=0, second=0, microsecond=0)
    if due <= now:
        due = now + timedelta(hours=3)
    return due.astimezone(timezone.utc).isoformat(timespec="seconds")


def publish_delayed(st: dict):
    """예약해 둔 페이스북 영상 공유 글을 시간이 되면 올린다."""
    if not facebook.enabled():
        return
    now = datetime.now(timezone.utc)
    for item in st["items"].values():
        due = item.get("fb_video_due")
        if not due or item.get("status") != "published" or datetime.fromisoformat(due) > now:
            continue
        done = item.setdefault("done", {})
        if "fb_video" in done:
            item.pop("fb_video_due", None)
            continue
        yt = re.search(r"https://(?:youtu\.be/|www\.youtube\.com/watch\?v=)[\w-]{11}", item.get("caption", ""))
        if not yt:
            item.pop("fb_video_due", None)
            continue
        try:
            _, link = facebook.share_link(yt.group(0), fb_video_message(item["caption"], item["article"].get("title", "")))
            done["fb_video"] = link
            item.pop("fb_video_due", None)
            item.setdefault("links", []).append(f"페이스북 영상 공유: {link}")
            save_state(st)
            tg.send_text(f"🎬 페이스북 영상 공유 게시 완료\n{item['article']['title']}\n{link}", reply_to=item.get("tg_msg_id"))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            item["fb_video_fail"] = item.get("fb_video_fail", 0) + 1
            if item["fb_video_fail"] >= 3:
                item.pop("fb_video_due", None)
                tg.send_text(f"⚠️ 페이스북 영상 공유 실패: {e}")
        save_state(st)


KST = timezone(__import__("datetime").timedelta(hours=9))
FB_VIDEO_HOUR = 21  # 밤 9시(KST)
FB_TAGS = "#CBS #크리스천노컷뉴스 #CBS뉴스 #교계뉴스 #한국교회"


SHORTS_TAGS = "#CBS #크리스천노컷뉴스 #CBS뉴스 #교계뉴스 #한국교회 #쇼츠"
SHORTS_LINE = "▶ 풀영상은 유튜브 'CBS크리스천노컷뉴스' 채널에서 확인할 수 있어요"


def shorts_caption(sh: dict) -> str:
    title = re.sub(r"^\s*\[CBS ?뉴스\]\s*", "", sh["title"]).strip()
    desc = "\n".join(ln for ln in (sh.get("description") or "").splitlines()
                     if ln.strip() and not re.search(r"https?://|^#", ln.strip()))[:900]
    parts = [title] + ([desc] if desc else []) + [SHORTS_LINE, SHORTS_TAGS]
    return "\n\n".join(parts)


def shorts_watch(st: dict, cfg: dict):
    """유튜브 채널에 새 쇼츠가 올라오면 텔레그램으로 알리고 영상 파일(답장)을 요청한다."""
    from src import shorts
    cid = cfg.get("youtube_channel_id")
    if not cid:
        return
    try:
        feed = shorts.feed(cid)
    except Exception as e:  # noqa: BLE001
        log("쇼츠 피드 확인 실패:", e)
        return
    seen = st.setdefault("shorts_seen", None)
    if seen is None:  # 처음 켤 때는 기존 쇼츠를 모두 '본 것'으로 처리
        st["shorts_seen"] = [s["id"] for s in feed]
        save_state(st)
        log(f"쇼츠 연동 시작: 기존 {len(feed)}건은 건너뜀")
        return
    for sh in reversed(feed):
        if sh["id"] in seen:
            continue
        shorts_ask(st, sh)
        seen.append(sh["id"])
        save_state(st)
        log("새 쇼츠 알림:", sh["id"], sh["title"])
    st["shorts_seen"] = seen[-200:]


def shorts_ask(st: dict, sh: dict, heading: str = "📱 새 유튜브 쇼츠가 올라왔어요"):
    """쇼츠 하나에 대해 텔레그램으로 알리고, 쿠키가 있으면 영상을 직접 받아 승인 요청까지 보낸다.
    자동으로 못 받으면 영상 파일(답장)을 요청한다."""
    sid = "s" + sh["id"]
    caption = shorts_caption(sh)
    auto = bool(env("YT_COOKIES"))
    sent = tg.send_text(
        f"{heading}\n\n{sh['title']}\nhttps://youtube.com/shorts/{sh['id']}\n\n" + (
        "영상을 유튜브에서 받아 오는 중이에요. 잠시 뒤 릴스 게시 승인 요청이 이어서 옵니다.\n"
        "못 받아 오면 다시 알려 드릴게요." if auto else
        "인스타 릴스로 올리려면 이 메시지에 '답장'으로 쇼츠 영상 파일을 보내 주세요 (20MB 이하, 동영상으로 보내면 자동으로 줄어들어요).\n"
        "올리지 않으려면 건너뛰기를 누르세요."),
        reply_markup={"inline_keyboard": [[{"text": "🗑 건너뛰기", "callback_data": f"skip:{sid}"}]]})
    item = st["items"][sid] = {"id": sid, "source": "short", "status": "awaiting_video", "created_at": NOW(),
                        "article": {"title": re.sub(r"^\s*\[CBS ?뉴스\]\s*", "", sh["title"]).strip(),
                                    "url": f"https://youtube.com/shorts/{sh['id']}"},
                        "caption": caption, "cards": [], "reel": None, "requested": "reel",
                        "ask_msg_id": sent["message_id"], "tg_msg_id": sent["message_id"]}
    save_state(st)
    if auto and not shorts_auto_download(item):
        shorts_ask_file(item)


def shorts_ask_file(item: dict):
    sent = tg.send_text("⚠️ 유튜브에서 영상을 자동으로 받지 못했어요 (쿠키가 만료됐을 수 있어요).\n"
                        "이 메시지나 위 알림에 '답장'으로 쇼츠 영상 파일을 보내 주시면 이어서 진행할게요.",
                        reply_to=item["ask_msg_id"])
    item["tg_msg_id"] = sent["message_id"]


def shorts_past(st: dict, cfg: dict, ids: list[str]):
    """이미 올라온(지난) 쇼츠를 골라 같은 텔레그램 승인 흐름에 넣는다. ids 가 비면 최근 쇼츠 2개."""
    from src import shorts
    feed = {s["id"]: s for s in shorts.feed(cfg["youtube_channel_id"])}
    if not ids:
        ids = [s for s in feed if "s" + s not in st["items"]][:2]
    for vid in ids:
        sid = "s" + vid
        it = st["items"].get(sid)
        if it and it["status"] == "awaiting_video" and env("YT_COOKIES"):
            log("영상 대기 중인 쇼츠 → 자동 다운로드 재시도:", vid)
            if not shorts_auto_download(it):
                shorts_ask_file(it)
            save_state(st)
            continue
        if sid in st["items"] and st["items"][sid]["status"] not in ("skipped",):
            log("이미 진행 중이거나 게시된 쇼츠라 건너뜀:", vid, st["items"][sid]["status"])
            continue
        sh = feed.get(vid) or shorts.info(vid)
        shorts_ask(st, sh, heading="📱 지난 유튜브 쇼츠를 릴스로 올려 볼까요?")
        save_state(st)
        log("지난 쇼츠 알림:", vid, sh["title"])


def shorts_receive_video(st: dict, item: dict, msg: dict):
    """답장으로 받은 영상을 릴스 규격(H.264/AAC mp4)으로 저장하고 승인 요청을 보낸다."""
    media = msg.get("video") or msg.get("document")
    if not media or (msg.get("document") and not str(media.get("mime_type", "")).startswith("video")):
        tg.send_text("영상 파일을 찾지 못했어요. 쇼츠 영상을 동영상(또는 파일)으로 보내 주세요.", reply_to=msg["message_id"])
        return
    raw = MEDIA_DIR / item["id"] / "src.mp4"
    try:
        tg.download_file(media["file_id"], raw)
    except ValueError:
        tg.send_text("⚠️ 20MB가 넘어서 받을 수 없어요. 텔레그램에서 '동영상'으로(압축해서) 다시 보내 주세요.",
                     reply_to=msg["message_id"])
        return
    shorts_make_reel(item, raw, msg["message_id"])


def shorts_auto_download(item: dict) -> bool:
    """YT_COOKIES 가 있으면 유튜브에서 직접 내려받아 바로 승인 요청까지 보낸다. 실패하면 False."""
    cookies = env("YT_COOKIES")
    if not cookies:
        return False
    from src import shorts
    vid = item["id"][1:]
    d = MEDIA_DIR / item["id"]
    ck = ROOT / ".yt_cookies.txt"
    try:
        ck.write_text(cookies if cookies.endswith("\n") else cookies + "\n")
        raw = shorts.download(vid, d, cookiefile=str(ck))
    except Exception as e:  # noqa: BLE001
        log("쇼츠 자동 다운로드 실패:", vid, repr(e)[:300])
        item["auto_fail"] = repr(e)[:200]
        return False
    finally:
        ck.unlink(missing_ok=True)
    if raw.name != "src.mp4":
        raw = raw.rename(d / "src.mp4")
    return shorts_make_reel(item, raw, item.get("ask_msg_id"))


def shorts_make_reel(item: dict, raw, reply_to) -> bool:
    out = MEDIA_DIR / item["id"] / "reel.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
                        "-movflags", "+faststart", str(out)], capture_output=True, text=True)
    raw.unlink(missing_ok=True)
    if r.returncode != 0 or not out.exists():
        tg.send_text("⚠️ 영상 변환에 실패했어요: " + r.stderr[-300:], reply_to=reply_to)
        return False
    item["reel"] = str(out.relative_to(ROOT))
    item["status"] = "pending"
    sent = tg.send_text(
        f"🎬 릴스 게시 (승인 필요)\n\n{ig_caption(item['caption'])}"
        "\n\n───\n✏️ 캡션을 고치려면 이 메시지에 '답장'으로 새 캡션 전체를 보내세요.",
        reply_markup={"inline_keyboard": [[{"text": "✅ 인스타 릴스 게시", "callback_data": f"pub:{item['id']}:reel"}],
                                          [{"text": "🗑 건너뛰기", "callback_data": f"skip:{item['id']}"}]]},
        reply_to=reply_to)
    item["tg_msg_id"] = sent["message_id"]
    (ROOT / ".need_pages").touch()
    log("쇼츠 영상 받음 → 릴스 승인 요청:", item["id"])
    return True


YT_REPORT_PREFIX = re.compile(r"^\s*\[CBS ?뉴스\]\s*")


def _norm_title(t: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "", YT_REPORT_PREFIX.sub("", t or ""))


def fbvideo_evening(st: dict, cfg: dict):
    """오늘 유튜브 채널에 올라온 리포트 영상을 골라 페이스북 페이지에 바로 공유한다 (저녁 8시 반, 승인 절차 없음).
    공유하는 링크는 그날 크리스천노컷뉴스 채널에 올라온 영상 링크뿐이다 (다른 채널·외부 링크 공유 금지).
    후보는 홈페이지 기사 목록이 아니라 유튜브 채널(RSS)에서 고른다: 홈페이지에 기사가 없는 리포트도 빠지지 않게.
    리포트 = 제목이 '[CBS 뉴스]' 로 시작하는 일반 영상 (쇼츠·'CBS뉴스 2612xx｜…외' 모음 영상 제외)."""
    if not facebook.enabled():
        return
    from src import shorts
    cid = cfg["youtube_channel_id"]
    src = cfg["source"]
    today = datetime.now(KST).date().isoformat()
    due = datetime.now(KST)  # 승인하면 바로 게시
    try:
        videos = shorts.feed(cid, shorts_only=False)
        short_ids = {s["id"] for s in shorts.feed(cid)}
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return
    used_videos = {re.sub(r".*/", "", it.get("video") or "") for it in st["items"].values()
                   if it.get("source") == "fbvideo"}
    used_titles = {_norm_title(it["article"].get("title", "")) for it in st["items"].values()
                   if it.get("source") == "fbvideo"}
    made = 0
    for v in videos:
        yid, raw = v["id"], v["title"]
        vid = "v" + yid
        if not YT_REPORT_PREFIX.match(raw) or yid in short_ids:
            continue
        try:
            pub_kst = datetime.fromisoformat(v["published"]).astimezone(KST).date().isoformat()
        except ValueError:
            continue
        title = YT_REPORT_PREFIX.sub("", raw).strip()
        if (pub_kst != today or vid in st["items"] or yid in used_videos or _norm_title(title) in used_titles
                or any(k in title for k in src["exclude_title_keywords"])):
            continue
        msg = f"{title}\n\n{FB_TAGS}\n\n👉 팔로우하고 더 많은 교계 소식 받아보세요!"
        # 사용자 지시(2026-12-17): 페이스북 영상 공유는 승인 없이 바로 게시
        item = {"id": vid, "source": "fbvideo", "status": "queued", "created_at": NOW(),
                "article": {"title": title, "url": ""}, "caption": msg,
                "video": f"https://youtu.be/{yid}", "due": due.astimezone(timezone.utc).isoformat(timespec="seconds"),
                "cards": [], "reel": None, "requested": "cards", "approved_by": "auto"}
        st["items"][vid] = item
        used_videos.add(yid)
        used_titles.add(_norm_title(title))
        save_state(st)
        _publish_fbvideo(st, item)
        made += 1
    log(f"페이스북 영상 공유 {made}건 자동 게시 (유튜브 채널 기준)")


def _yt_public_from_channel(url: str, cid: str) -> bool:
    """영상이 지금 공개 상태이고 크리스천노컷뉴스 채널 영상인지 (비공개·삭제·다른 채널이면 공유하지 않는다)."""
    from src import shorts
    yid = re.sub(r".*/", "", url)
    try:
        r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://youtu.be/{yid}", "format": "json"},
                         headers=shorts.UA, timeout=20)
        if r.status_code != 200:
            return False
        # 채널 RSS 피드에 있으면 그 채널 영상 (영상 페이지는 GitHub 서버에서 접속 제한(google.com/sorry)에 자주 걸림)
        try:
            if any(yid in (it.get("id", "") + it.get("url", "")) for it in shorts.feed(cid, shorts_only=False)):
                return True
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        html = requests.get(f"https://www.youtube.com/watch?v={yid}", headers=shorts.UA, timeout=30).text
        m = re.search(r'"channelId":"(UC[\w-]{22})"', html)
        return bool(m) and m.group(1) == cid
    except requests.RequestException:
        return False


def _publish_fbvideo(st: dict, item: dict):
    if datetime.fromisoformat(item["due"]) > datetime.now(timezone.utc):
        return  # 아직 밤 9시 전
    cid = load_config().get("youtube_channel_id")
    if cid and not _yt_public_from_channel(item["video"], cid):
        item["status"] = "failed"
        item["fail_reason"] = "영상이 비공개·삭제됐거나 크리스천노컷뉴스 채널 영상이 아님"
        save_state(st)
        tg.send_text(f"⚠️ 페이스북 영상 공유 건너뜀 ({item['fail_reason']})\n{item['article']['title']}\n{item['video']}")
        return
    try:
        _, link = facebook.share_link(item["video"], item["caption"])
        item["status"] = "published"
        item["published_at"] = NOW()
        item["done"] = {"fb_video": link}
        item["links"] = [f"페이스북 영상 공유: {link}"]
        save_state(st)
        try:
            if item.get("tg_msg_id"):
                tg.edit_markup_done(item["tg_msg_id"], "✅ 게시 완료")
            tg.send_text(f"✅ 페이스북 영상 공유 게시 완료\n{item['article']['title']}\n{link}", reply_to=item.get("tg_msg_id"))
        except Exception:  # noqa: BLE001  알림 실패는 게시 결과에 영향 없음
            traceback.print_exc()
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        item["fail_count"] = item.get("fail_count", 0) + 1
        if item["fail_count"] >= 3:
            item["status"] = "failed"
        tg.send_text(f"⚠️ 페이스북 영상 공유 실패({item['fail_count']}/3): {e}", reply_to=item.get("tg_msg_id"))
    save_state(st)


def ig_caption(caption: str) -> str:
    """인스타는 캡션 링크가 눌리지 않으므로 주소 줄을 빼고 프로필 링크로 안내한다."""
    lines = [ln for ln in caption.splitlines() if not re.search(r"https?://", ln)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def fb_video_message(caption: str, title: str = "") -> str:
    """페이스북 영상 공유 글 (언론사 페이지에서 흔한 형식): 기사 제목 + 해시태그 + 팔로우 안내.
    링크는 게시글에 미리보기로 붙는다."""
    first = next((ln.strip() for ln in caption.strip().splitlines() if ln.strip()), "")
    tags = [ln.strip() for ln in caption.strip().splitlines() if ln.strip().startswith("#")]
    head = title.strip() or first
    return f"{head}\n\n" + (tags[-1] + "\n\n" if tags else "") + "👉 팔로우하고 더 많은 교계 소식 받아보세요!"


def _manual_stale(item: dict) -> str:
    """승인 요청 뒤 manual 폴더 이미지가 바뀌었으면(덮어쓰기 수정) 이전 복사본이 게시되지 않게 막는다."""
    if item.get("source") != "manual" or not item.get("manual_folder"):
        return ""
    folder = MANUAL_DIR / item["manual_folder"]
    if not folder.is_dir():
        return ""
    imgs = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMG_EXT)
    if len(imgs) != len(item.get("cards") or []):
        return "승인 요청 이후 카드 장수가 바뀌었습니다. 새 _vN 폴더로 다시 올려 주세요."
    for src, snap in zip(imgs, item["cards"]):
        a = Image.open(src).convert("RGB")
        b = Image.open(ROOT / snap).convert("RGB")
        if a.size != b.size:
            return f"승인 요청 이후 {src.name} 가 바뀌었습니다. 새 _vN 폴더로 다시 올려 주세요."
        diff = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 40 else 0)
        if diff.getbbox() and sum(diff.histogram()[255:]) > a.size[0] * a.size[1] // 500:
            return f"승인 요청 이후 {src.name} 가 수정됐습니다(게시 복사본과 다름). 새 _vN 폴더로 다시 올려 주세요."
    return ""


def publish_queued(st: dict):
    """게시 대상별로 완료 여부를 기록해, 일부만 실패해도 이미 올라간 곳에 중복 게시하지 않는다."""
    for item in st["items"].values():
        if item["status"] != "queued":
            continue
        if item.get("source") == "fbvideo":
            _publish_fbvideo(st, item)
            continue
        what = item.get("requested", "cards")
        stale = _manual_stale(item)
        if stale:
            item["status"] = "failed"
            item["error"] = stale
            log(f"{item['id']}: {stale}")
            try:
                tg.send_text(f"⚠️ {item.get('manual_folder')}: {stale}")
            except Exception:  # noqa: BLE001
                pass
            save_state(st)
            continue
        card_urls = [public_url(ROOT / p) for p in item["cards"]]
        reel_url = public_url(ROOT / item["reel"]) if item.get("reel") else None
        need = card_urls[:1] + ([reel_url] if what in ("reel", "both") and reel_url else [])
        if not need:
            continue
        if not all(_url_ready(u) for u in need):
            log(f"{item['id']}: 미디어가 아직 공개 URL 에 반영되지 않음 → Pages 재배포 후 다음 실행에서 재시도")
            (ROOT / ".need_pages").touch()  # 워크플로가 이 표시를 보고 Pages 를 다시 배포
            continue

        targets = []
        if what in ("cards", "both"):
            targets.append("cards")
        if what in ("reel", "both") and reel_url:
            targets.append("reel")
        # 페이스북: 카드뉴스 + (유튜브 영상이 있으면) 짧은 문구의 영상 공유 게시글
        yt = re.search(r"https://(?:youtu\.be/|www\.youtube\.com/watch\?v=)[\w-]{11}", item.get("caption", ""))
        if what in ("cards", "both") and facebook.enabled():
            targets.append("facebook")
            # 영상 공유 글은 카드뉴스와 분리: 그날 기사 영상을 밤 9시에 따로 (fbvideo_evening)
        done = item.setdefault("done", {})
        labels = {"cards": "인스타 카드뉴스", "reel": "인스타 릴스", "facebook": "페이스북",
                  "fb_video": "페이스북 영상 공유"}
        errors = []
        for t in targets:
            if t in done:
                continue
            try:
                if t == "cards":
                    _, link = instagram.publish_carousel(card_urls, ig_caption(item["caption"]))
                elif t == "reel":
                    # 표지: 카드가 있으면 첫 카드, 없으면 제목이 나오는 장면(기본 2초)
                    _, link = instagram.publish_reel(reel_url, ig_caption(item["caption"]),
                                                    cover_url=card_urls[0] if card_urls else None,
                                                    thumb_offset_ms=item.get("thumb_offset_ms", 2000))
                elif t == "facebook":
                    _, link = facebook.publish_photos(card_urls, item["caption"])
                else:
                    _, link = facebook.share_link(yt.group(0), fb_video_message(item["caption"], item["article"].get("title", "")))
                done[t] = link
                save_state(st)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                errors.append(f"{labels[t]}: {e}")

        results = [f"{labels[t]}: {done[t]}" for t in targets if t in done]
        if not errors:
            (ROOT / ".need_pages").touch()  # 프로필 링크 페이지에 새 게시글 반영
            item["status"] = "published"
            item["published_at"] = NOW()
            item["links"] = results
            tg.edit_markup_done(item["tg_msg_id"], "✅ 게시 완료")
            tg.send_text("✅ 게시 완료\n" + item["article"]["title"] + "\n\n" + "\n".join(results),
                         reply_to=item["tg_msg_id"])
        else:
            item["fail_count"] = item.get("fail_count", 0) + 1
            if item["fail_count"] >= 3:
                item["status"] = "failed"
            msg = f"⚠️ 게시 실패({item['fail_count']}/3)\n" + "\n".join(errors)
            if results:
                msg += "\n\n이미 게시된 곳(다시 올리지 않음):\n" + "\n".join(results)
            tg.send_text(msg, reply_to=item["tg_msg_id"])
        save_state(st)


# ------------------------------------------------------------------ 유지보수

def maintain(st: dict, cfg: dict):
    # 1) 오래된 미디어 정리
    keep = cfg["media"]["keep_days"] * 86400
    for d in MEDIA_DIR.glob("*"):
        if d.is_dir() and (d.name.isdigit() or re.fullmatch(r"m[0-9a-f]{10}|s[\w-]{11}", d.name)) and time.time() - d.stat().st_mtime > keep:
            item = st["items"].get(d.name)
            if not item or item["status"] in ("published", "skipped", "failed"):
                shutil.rmtree(d, ignore_errors=True)
                st["items"].pop(d.name, None)

    # 2) 인스타 토큰 갱신 (30일마다). GH_PAT 가 있으면 Secrets 를 자동 갱신, 없으면 텔레그램으로 알림
    if not instagram.needs_refresh():
        save_state(st)
        return  # 통합 로그인 시스템 사용자 토큰은 만료되지 않음
    last = st.get("ig_token_refreshed_at")
    age_days = (time.time() - datetime.fromisoformat(last).timestamp()) / 86400 if last else None
    if age_days is None:
        st["ig_token_refreshed_at"] = NOW()
    elif age_days > 30:
        try:
            new_token = instagram.refresh_token()
            if env("GH_PAT"):
                subprocess.run(["gh", "secret", "set", "IG_ACCESS_TOKEN", "--body", new_token,
                                "--repo", env("GITHUB_REPOSITORY")],
                               check=True, env={**os.environ, "GH_TOKEN": env("GH_PAT")})
                log("IG 토큰 갱신 및 Secret 업데이트 완료")
                st["ig_token_refreshed_at"] = NOW()
            elif age_days > 50:
                tg.send_text("🔑 인스타그램 토큰 만료가 가까워졌습니다(60일). README 의 '토큰 갱신' 절차로 "
                             "IG_ACCESS_TOKEN 을 새로 넣어 주세요. (GH_PAT 를 등록하면 자동 갱신됩니다)")
        except Exception as e:  # noqa: BLE001
            log("토큰 갱신 실패:", e)
    save_state(st)


# ------------------------------------------------------------------ 진입점

def main(argv):
    cfg = load_config()
    cmd = argv[1] if len(argv) > 1 else "run"
    st = load_state()

    if cmd == "run":
        for step in (lambda: process_telegram(st), lambda: publish_queued(st), lambda: publish_delayed(st),
                     lambda: check_manual(st), lambda: shorts_watch(st, cfg), lambda: maintain(st, cfg)):
            try:
                step()
            except Exception:  # noqa: BLE001  한 단계가 실패해도 나머지는 진행
                traceback.print_exc()
        save_state(st)
    elif cmd == "article" and not env("ANTHROPIC_API_KEY"):
        # 키 없이: 기사(쉼표로 여러 개)를 inbox/ 로 수집만 한다
        for aid in argv[2].replace(" ", "").split(","):
            if not aid:
                continue
            try:
                st["items"][aid] = collect(aid, cfg)
                if aid not in st["seen_ids"]:
                    st["seen_ids"].append(aid)
                log(f"수집 완료: {aid}")
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        save_state(st)
    elif cmd == "article":
        aid = argv[2]
        item = generate(aid, cfg)
        item["tg_msg_id"] = tg.send_preview(
            item, [ROOT / p for p in item["cards"]], ROOT / item["reel"] if item["reel"] else None)
        st["items"][aid] = item
        if aid not in st["seen_ids"]:
            st["seen_ids"].append(aid)
        save_state(st)
    elif cmd == "digest":
        for step in (lambda: process_telegram(st), lambda: publish_queued(st),
                     lambda: daily_digest(st, cfg)):
            try:
                step()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        save_state(st)
    elif cmd == "check":
        # 게시 없이 연결 상태만 확인해 텔레그램으로 알림
        lines = ["🔎 연결 점검"]
        try:
            lines.append(f"✅ 인스타 계정 ID: {instagram._ig_id()}")
            # 게시 권한 확인: 게시하지 않는 임시 컨테이너만 만들어 본다 (24시간 뒤 자동 삭제)
            pub = [it for it in st["items"].values() if it.get("status") == "published" and it.get("cards")]
            if pub:
                from src.media_host import public_url as _pu
                c = instagram._post(f"{instagram._ig_id()}/media",
                                    {"image_url": _pu(ROOT / pub[-1]["cards"][0]), "is_carousel_item": "true"})
                lines.append(f"✅ 인스타 게시 권한 OK (임시 컨테이너 {c.get('id')}, 게시 안 함)")
        except Exception as e:  # noqa: BLE001
            lines.append(f"❌ 인스타: {e}")
        if facebook.enabled():
            try:
                js = facebook._req("GET", "me", {"fields": "id,name"})
                lines.append(f"✅ 페이스북 페이지: {js.get('name')} ({js['id']})")
                try:
                    ig = facebook._req("GET", "me", {"fields": "instagram_business_account{id,username}"})
                    iba = ig.get("instagram_business_account")
                    lines.append(f"🔗 페이지 토큰으로 본 인스타: {iba.get('username')} ({iba.get('id')})" if iba
                                 else "🔗 페이지에 연결된 인스타 계정 없음")
                except Exception as e:  # noqa: BLE001
                    lines.append(f"🔗 페이지 토큰으로 인스타 확인 실패: {e}")
            except Exception as e:  # noqa: BLE001
                lines.append(f"❌ 페이스북: {e}")
        else:
            lines.append("➖ 페이스북: FB_PAGE_TOKEN 없음 (인스타만 게시)")
        log(" / ".join(lines))
        tg.send_text("\n".join(lines))
    elif cmd == "thumbs":  # thumbs:<유튜브ID>:<기사ID> → inbox/<기사ID>/yt_*.jpg (영상 장면 썸네일·스토리보드)
        _, vid, aid = argv[2].split(":", 2)
        out = ROOT / "inbox" / aid
        out.mkdir(parents=True, exist_ok=True)
        ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
        for name in ("maxresdefault", "maxres1", "maxres2", "maxres3", "hq1", "hq2", "hq3", "sddefault"):
            r = requests.get(f"https://i.ytimg.com/vi/{vid}/{name}.jpg", headers=ua, timeout=30)
            print(name, r.status_code, len(r.content))
            if r.status_code == 200 and len(r.content) > 3000:
                (out / f"yt_{name}.jpg").write_bytes(r.content)
        # 스토리보드(영상 전체 장면 격자)
        try:
            html = requests.get(f"https://www.youtube.com/watch?v={vid}", headers=ua, timeout=30).text
            m = re.search(r'"spec":"(https://i\.ytimg\.com/sb/[^"]+)"', html)
            print("storyboard spec:", (m.group(1)[:200] if m else "없음"))
            if m:
                spec = m.group(1).replace("\\u0026", "&").split("|")
                base, levels = spec[0], spec[1:]
                lv = len(levels) - 1
                w, h, cnt, cols, rows, _, nm, sig = levels[-1].split("#")
                n = 0
                for i in range(60):
                    url = base.replace("$L", str(lv)).replace("$N", nm.replace("$M", str(i))) + "&sigh=" + sig
                    r = requests.get(url, headers=ua, timeout=30)
                    if r.status_code != 200:
                        print("sheet", i, r.status_code); break
                    (out / f"yt_sb{i:02d}.jpg").write_bytes(r.content); n += 1
                print("storyboard", w, h, cnt, cols, rows, "sheets", n)
        except Exception as e:  # noqa: BLE001
            print("storyboard 실패:", e)
        # 기사 페이지(노컷뉴스 본판 등)의 사진
        for page in argv[3:]:
            try:
                html = requests.get(page, headers=ua, timeout=30).text
                imgs = sorted(set(re.findall(r'https://(?:file\d?|image)\.nocutnews\.co\.kr/[^"\'\s]+?\.(?:jpg|jpeg|png)', html)))
                print(page, "사진", len(imgs))
                for j, u in enumerate(imgs[:12]):
                    r = requests.get(u, headers=ua, timeout=30)
                    if r.status_code == 200 and len(r.content) > 8000:
                        (out / f"pg_{j:02d}.jpg").write_bytes(r.content); print(" ", u)
            except Exception as e:  # noqa: BLE001
                print("페이지 실패:", page, e)
        return 0
    elif cmd == "shortspast":  # shortspast[:id1,id2] → 지난 쇼츠를 텔레그램 승인 흐름으로
        ids = [x for x in (argv[2].split(":", 1)[1] if len(argv) > 2 and ":" in argv[2] else "").replace(" ", "").split(",") if x]
        shorts_past(st, cfg, ids)
        save_state(st)
        return 0
    elif cmd == "ytlist":  # 채널 최근 영상(쇼츠 제외) 목록
        from src import shorts
        for it in shorts.feed(cfg["youtube_channel_id"], shorts_only=False):
            print("YT", it["published"][:16], it["id"], it["title"][:80])
        return 0
    elif cmd == "tgcheck":  # 텔레그램 수신 점검 (웹훅 설정 여부, 대기 중인 업데이트)
        print("webhook:", tg._call("getWebhookInfo"))
        ups = tg._call("getUpdates", {"offset": st["tg_offset"], "timeout": 0})
        print("state offset:", st["tg_offset"], "대기 업데이트:", len(ups), [u["update_id"] for u in ups][:10])
        return 0
    elif cmd == "ytget":  # ytget:<유튜브ID>:<폴더> → inbox/<폴더>/yt_<ID>.mp4 (릴스 배경 영상용, 720p)
        _, vid, folder = argv[2].split(":", 2)
        from src import shorts
        out = ROOT / "inbox" / folder
        ck = ROOT / ".yt_cookies.txt"
        cookies = env("YT_COOKIES") or ""
        try:
            if cookies:
                ck.write_text(cookies if cookies.endswith("\n") else cookies + "\n")
            p = shorts.download(vid, out, cookiefile=str(ck) if cookies else None, max_height=720, full_url=True)
        finally:
            ck.unlink(missing_ok=True)
        dst = out / f"yt_{vid}.mp4"
        p.rename(dst)
        log("ytget:", dst, dst.stat().st_size, "bytes")
        return 0
    elif cmd == "shortsprobe":
        from src import shorts
        cid = cfg.get("youtube_channel_id") or shorts.resolve_channel_id("lkIV6tvvceg")
        print("channel_id:", cid)
        try:
            found = shorts.feed(cid)
        except Exception as e:
            print("shorts feed FAILED:", repr(e)[:200]); found = []
        for it in found:
            print("short", it["published"][:16], it["id"], it["title"][:50])
        if not found:
            found = shorts.feed(cid, shorts_only=False)[:1]
            print("쇼츠 없음 → 일반 영상으로 다운로드 시험:", found[0]["id"])
        if found:
            try:
                p = shorts.download(found[0]["id"], ROOT / "_probe")
                print("download OK:", p.name, p.stat().st_size, "bytes")
            except Exception as e:
                print("download FAILED:", repr(e)[:500])
        return 0
    elif cmd == "fbvideo":
        for step in (lambda: process_telegram(st), lambda: publish_queued(st), lambda: fbvideo_evening(st, cfg)):
            try:
                step()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        save_state(st)
    elif cmd == "fbstats":
        # 페이스북 페이지 현황·최근 게시글 반응을 로그로 출력 (게시 없음)
        import json as _json
        pg = facebook._req("GET", "me", {"fields": "id,name,fan_count,followers_count,category,link"})
        print("FBSTATS_PAGE", _json.dumps(pg, ensure_ascii=False))
        posts = facebook._req("GET", "me/posts", {
            "fields": "id,created_time,message,permalink_url,status_type,attachments{media_type,type,title},"
                      "shares,reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)",
            "limit": "100"})
        for p_ in posts.get("data", []):
            print("FBSTATS_POST", _json.dumps({
                "t": p_.get("created_time"), "type": p_.get("status_type"),
                "media": ((p_.get("attachments") or {}).get("data") or [{}])[0].get("type"),
                "react": p_.get("reactions", {}).get("summary", {}).get("total_count"),
                "comm": p_.get("comments", {}).get("summary", {}).get("total_count"),
                "share": (p_.get("shares") or {}).get("count", 0),
                "msg": (p_.get("message") or "")[:60].replace("\n", " "),
                "url": p_.get("permalink_url")}, ensure_ascii=False))
    elif cmd == "fbpage":
        # 다른 공개 페이지 조회 (읽기 전용): fbpage:<페이지 아이디>
        import json as _json
        name = argv[2].split(":", 1)[1]
        for fields in ("name,fan_count,followers_count,category,about,link",
                       "posts.limit(50){created_time,message,status_type,permalink_url,shares,"
                       "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)}"):
            try:
                print("FBPAGE", _json.dumps(facebook._req("GET", name, {"fields": fields}), ensure_ascii=False))
            except Exception as e:  # noqa: BLE001
                print("FBPAGE_ERR", e)
    elif cmd == "delete":
        # 사람이 요청한 게시글 삭제: delete:<인스타 또는 페이스북 게시글 주소>,<...>
        out = []
        for url in argv[2].split(":", 1)[1].split(","):
            url = url.strip()
            if not url:
                continue
            try:
                m = re.search(r"instagram\.com/(?:p|reel)/([\w-]+)", url)
                if m:
                    js = instagram._get(f"{instagram._ig_id()}/media", {"fields": "id,permalink", "limit": "50"})
                    hit = [x["id"] for x in js.get("data", []) if m.group(1) in x.get("permalink", "")]
                    if not hit:
                        raise RuntimeError("최근 게시물에서 찾지 못함")
                    r = requests.delete(f"{instagram.GRAPH}/{hit[0]}", params={"access_token": instagram._token()}, timeout=60).json()
                    if "error" in r:
                        raise RuntimeError(r["error"])
                else:
                    m = re.search(r"/posts/(\d+)", url) or re.search(r"(\d+_\d+)", url)
                    pid = m.group(1)
                    try:
                        facebook._req("DELETE", f"{facebook.page_id()}_{pid}" if "_" not in pid else pid)
                    except Exception:  # noqa: BLE001
                        facebook._req("DELETE", pid)
                out.append(f"🗑 삭제 완료: {url}")
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                out.append(f"⚠️ 삭제 실패: {url}\n{e}")
        log(" / ".join(out))
        tg.send_text("\n".join(out))
    elif cmd == "manual":
        process_telegram(st)
        publish_queued(st)
        check_manual(st)
        save_state(st)
    elif cmd == "local":
        item = generate(argv[2], cfg)
        print(item["caption"])
        print("결과물:", item["cards"], item["reel"])
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
