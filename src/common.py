"""공통 설정/상태 관리."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = ROOT / "state" / "state.json"
MEDIA_DIR = ROOT / "media"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 CBS-Insta-Bot"
)


def load_config() -> dict:
    with open(ROOT / "config.json", encoding="utf-8") as f:
        return json.load(f)


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    val = os.environ.get(name, default)
    if required and not val:
        raise RuntimeError(f"환경변수 {name} 가 설정되지 않았습니다 (GitHub Secrets 확인).")
    return val


def load_state() -> dict:
    if STATE_PATH.exists():
        with open(STATE_PATH, encoding="utf-8") as f:
            st = json.load(f)
    else:
        st = {}
    st.setdefault("seen_ids", [])
    st.setdefault("items", {})          # article_id -> item dict
    st.setdefault("tg_offset", 0)
    st.setdefault("bootstrapped", False)
    return st


def save_state(st: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # seen_ids 가 무한히 커지지 않도록 최근 2000개만 유지
    st["seen_ids"] = st["seen_ids"][-2000:]
    tmp = STATE_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    tmp.replace(STATE_PATH)


def log(*args):
    print("[cbs-insta]", *args, flush=True)
