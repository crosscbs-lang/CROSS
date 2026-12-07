"""기사 → 카드뉴스 문구/캡션/해시태그 (Claude API, 실패 시 규칙 기반 대체)."""
import json
import re

import requests

from .common import env, log

SYSTEM = """당신은 CBS 크리스천노컷뉴스 인스타그램 담당 에디터입니다.
기사 한 편을 인스타그램 카드뉴스로 재구성합니다.

원칙:
- 기사에 있는 사실만 씁니다. 숫자·이름·직함·교단명·날짜는 기사 표기 그대로. 추측·평가·과장 금지.
- 인물 발언은 기사에 나온 표현을 짧게 인용하되 따옴표로 표시합니다.
- 보도 매체의 중립적 톤. 이모지는 캡션에만 1~3개.
- 한 카드 본문은 2~3문장, 90자 이내. 모바일에서 한눈에 읽히게.
- 반드시 JSON 만 출력합니다."""

USER_TMPL = """다음 기사를 카드뉴스로 만들어 주세요.

[제목] {title}
[부제] {subtitle}
[본문]
{body}

출력 형식(JSON):
{{
  "cover_title": "표지 제목 (30자 이내, 핵심을 살린 헤드라인)",
  "cover_kicker": "표지 상단 짧은 라벨 (예: 교계 | 선교 | 이단대응 등, 6자 이내)",
  "slides": [ {{"heading": "소제목 (15자 이내)", "body": "본문 2~3문장, 90자 이내"}} ],   // 정확히 {n}개
  "caption": "인스타 캡션 본문 (3~5문장, 첫 줄은 후킹 문장, 마지막에 '기사 전문은 프로필 링크에서' 안내)",
  "hashtags": ["#해시태그", "... 기사 특화 5~8개"]
}}"""


def _call_claude(article, n_slides: int, cfg: dict) -> dict | None:
    key = env("ANTHROPIC_API_KEY")
    if not key:
        return None
    body = article.body[:6000]
    payload = {
        "model": cfg["llm"]["model"],
        "max_tokens": cfg["llm"]["max_tokens"],
        "system": SYSTEM,
        "messages": [{
            "role": "user",
            "content": USER_TMPL.format(title=article.title, subtitle=article.subtitle, body=body, n=n_slides),
        }],
    }
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json=payload, timeout=120,
    )
    r.raise_for_status()
    text = "".join(b.get("text", "") for b in r.json().get("content", []))
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("LLM 응답에서 JSON을 찾지 못함")
    data = json.loads(m.group(0))
    data["slides"] = data.get("slides", [])[:n_slides]
    return data


def _fallback(article, n_slides: int) -> dict:
    """API 키가 없거나 실패했을 때: 본문 앞 문장들로 단순 구성."""
    sents = re.split(r"(?<=[다요])\.\s+|\n", article.body)
    sents = [s.strip().rstrip(".") + "." for s in sents if len(s.strip()) > 15]
    slides = []
    for i in range(n_slides):
        chunk = sents[i * 2:(i + 1) * 2]
        if not chunk:
            break
        slides.append({"heading": "", "body": " ".join(chunk)[:110]})
    return {
        "cover_title": article.title,
        "cover_kicker": "교계",
        "slides": slides,
        "caption": f"{article.title}\n\n{article.description}\n\n기사 전문은 프로필 링크에서 확인하세요.",
        "hashtags": [],
    }


def summarize(article, cfg: dict) -> dict:
    n = cfg["content"]["body_slides"]
    try:
        data = _call_claude(article, n, cfg)
        if data:
            log("Claude 요약 완료")
            data["_engine"] = "claude"
            return data
    except Exception as e:  # noqa: BLE001
        log("Claude 요약 실패 → 규칙 기반 대체:", e)
    data = _fallback(article, n)
    data["_engine"] = "fallback"
    return data


def build_caption(summary: dict, article, cfg: dict) -> str:
    tags = list(dict.fromkeys(summary.get("hashtags", []) + cfg["content"]["default_hashtags"]))
    tags = [t if t.startswith("#") else f"#{t}" for t in tags][:15]
    credit = f"\n\n📰 {cfg['brand']['name']}"
    if article.reporter:
        credit += f" {article.reporter} 기자"
    return f"{summary['caption'].strip()}{credit}\n🔗 {article.url}\n\n{' '.join(tags)}"[:2150]
