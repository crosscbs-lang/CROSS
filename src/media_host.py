"""Instagram API 는 공개 URL 의 이미지/영상만 받는다.

기본: 이 저장소의 GitHub Pages(https://<owner>.github.io/<repo>/media/...)로 노출.
      Pages 는 jpg/mp4 를 올바른 Content-Type 으로 제공하므로 Instagram 이 안정적으로 가져간다.
      (저장소는 public 이어야 함 — 코드와 생성 이미지뿐이고 비밀값은 Secrets 에만 있음)
대안: MEDIA_BASE_URL 에 별도 공개 스토리지 주소(예: Cloudflare R2 공개 버킷) 지정.
"""
from pathlib import Path

from .common import ROOT, env


def base_url() -> str:
    base = env("MEDIA_BASE_URL")
    if base:
        return base.rstrip("/")
    owner, repo = env("GITHUB_REPOSITORY", required=True).split("/", 1)
    if repo.lower() == f"{owner.lower()}.github.io":
        return f"https://{owner.lower()}.github.io"
    return f"https://{owner.lower()}.github.io/{repo}"


def public_url(path: Path) -> str:
    rel = Path(path).resolve().relative_to(ROOT).as_posix()
    return f"{base_url()}/{rel}"
