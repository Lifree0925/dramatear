"""场景抽帧：按场景规划首/中/尾帧并调用 ffmpeg 落盘。

低字幕剧的画面是主证据，因此每场景抽 5 帧；普通剧 4 帧，其中中点前后
两张近似「差异最大帧」，避免再跑一次帧差分析拖慢预处理。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from app.core.subprocess_utils import run_hidden
from app.pipeline.p1_preprocess.scenes import FfmpegError, find_ffmpeg

NORMAL_FRACTIONS = (0.0, 0.44, 0.56, 0.99)
LOW_SUBTITLE_FRACTIONS = (0.1, 0.3, 0.5, 0.7, 0.9)
FRAME_TIMEOUT = 120
# 容器时长常比最后可解码帧略长，尾帧必须提前一点，否则 ffmpeg 返回 0 却无输出。
FRAME_END_MARGIN = 0.25


def format_seconds(value: float) -> str:
    """文件名里的秒数保留毫秒，短场景也不会重名。"""
    text = f"{max(0.0, float(value)):.3f}".rstrip("0").rstrip(".")
    return text or "0"


def plan_frames(
    scenes: list[dict[str, float]],
    *,
    episode: int = 1,
    low_subtitle: bool = False,
    start_index: int = 1,
) -> list[dict[str, object]]:
    """返回逐帧计划；filename 即 episodes JSON 中引用的相对文件名。"""
    fractions = LOW_SUBTITLE_FRACTIONS if low_subtitle else NORMAL_FRACTIONS
    plans: list[dict[str, object]] = []
    for offset, scene in enumerate(scenes):
        scene_number = start_index + offset
        start = float(scene["start"])
        end = float(scene["end"])
        seen: set[str] = set()
        for fraction in fractions:
            moment = round(start + (end - start) * fraction, 3)
            if end - start > FRAME_END_MARGIN * 2:
                moment = min(moment, round(end - FRAME_END_MARGIN, 3))
            if moment >= end:
                moment = round(max(start, end - 0.05), 3)
            seconds = format_seconds(moment)
            if seconds in seen:
                continue
            seen.add(seconds)
            plans.append(
                {
                    "scene_index": scene_number,
                    "scene_id": f"EP{episode}-S{scene_number}",
                    "time": moment,
                    "filename": f"ep{episode}_s{scene_number}_{seconds}.jpg",
                }
            )
    return plans


def extract_frames(
    video_path: str | Path,
    plans: list[dict[str, object]],
    output_dir: str | Path,
    *,
    ffmpeg: str | None = None,
    timeout: int = FRAME_TIMEOUT,
) -> tuple[list[dict[str, object]], list[str]]:
    """按计划逐帧抽取，单帧失败只记警告，不影响其余场景。"""
    ffmpeg = ffmpeg or find_ffmpeg()
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    generated: list[dict[str, object]] = []
    warnings: list[str] = []
    for plan in plans:
        output = target_dir / str(plan["filename"])
        command = [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            # 放在 -i 前做快速 seek，长视频逐帧抽也能保持秒级响应。
            "-ss",
            f"{float(plan['time']):.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(output),
        ]
        try:
            proc = run_hidden(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            warnings.append(f"抽帧超时：{plan['filename']}（{timeout}s）")
            continue
        except OSError as exc:
            raise FfmpegError(f"ffmpeg 抽帧无法启动：{exc}") from exc

        if proc.returncode == 0 and output.is_file() and output.stat().st_size > 0:
            generated.append(plan)
        else:
            detail = (proc.stderr or "").strip().splitlines()
            reason = detail[-1] if detail else f"exit {proc.returncode}"
            warnings.append(f"抽帧失败：{plan['filename']}（{reason}）")
    return generated, warnings
