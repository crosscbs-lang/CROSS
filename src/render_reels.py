"""카드 프레임(1080x1920) → 릴스 MP4 (ffmpeg, 줌 + 크로스페이드, BGM 선택)."""
import subprocess
from pathlib import Path

from .common import ROOT, log
from .render_cards import REELS_SIZE, render_all

FPS = 30
FADE = 0.5


def build_reel(summary, article, brand, photo_path, out_dir: Path, cfg: dict) -> Path:
    frames = render_all(summary, article, brand, photo_path, out_dir / "_reel_frames", size=REELS_SIZE, prefix="frame")
    per = float(cfg["content"]["reels_seconds_per_slide"])
    out = out_dir / "reel.mp4"
    n = len(frames)
    W, H = REELS_SIZE

    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for f in frames:
        cmd += ["-i", str(f)]  # 정지 이미지 1장 → zoompan 이 d 프레임 생성

    bgm = ROOT / cfg["content"].get("bgm_path", "")
    total = per * n + FADE
    if cfg["content"].get("bgm_path") and bgm.exists():
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
    else:
        cmd += ["-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=stereo"]
    audio_idx = n

    # 각 장면: 살짝 줌인(켄 번즈) → 크로스페이드 연결
    frames_per = int((per + FADE) * FPS)
    parts = []
    for i in range(n):
        parts.append(
            f"[{i}:v]scale={W * 2}:{H * 2},zoompan=z='min(1+0.0006*on,1.06)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_per}:s={W}x{H}:fps={FPS},"
            f"setsar=1,format=yuv420p[v{i}]"
        )
    last = "v0"
    for i in range(1, n):
        off = per * i
        parts.append(f"[{last}][v{i}]xfade=transition=fade:duration={FADE}:offset={off:.2f}[x{i}]")
        last = f"x{i}"
    parts.append(f"[{audio_idx}:a]atrim=0:{total:.2f},afade=t=out:st={total - 1.2:.2f}:d=1.2[a]")
    cmd += [
        "-filter_complex", ";".join(parts),
        "-map", f"[{last}]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        "-t", f"{total:.2f}", str(out),
    ]
    subprocess.run(cmd, check=True)
    log(f"릴스 생성: {out.name} ({total:.1f}초)")
    return out
