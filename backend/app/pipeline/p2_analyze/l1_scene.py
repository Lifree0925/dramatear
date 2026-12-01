"""L1 场景卡调用器：多模态逐场景观察。

L1 成本与收益按 coverage_level 分档（开发文档 6.2）：
high 只补首集前 3 场景，mid 只补无台词场景，low 每场景必做。
无帧或视觉模型不可用时返回空列表并标记 l1_skipped，由 L2 走台词降级。
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.pipeline.p2_analyze._llm import CardValidationError, chat_card
from app.pipeline.p2_analyze.prompts import build_l1_messages
from app.pipeline.p2_analyze.provider import ProviderError
from app.pipeline.p2_analyze.schemas import SceneCard

logger = logging.getLogger(__name__)

MAX_FRAMES_PER_SCENE = 5
HIGH_OPENING_SCENES = 3


@dataclass
class L1Outcome:
    """L1 执行结果；skipped 用于汇总与报告质量声明。"""

    cards: list[SceneCard] = field(default_factory=list)
    skipped: bool = False
    reason: str = ""
    warnings: list[str] = field(default_factory=list)


def _coverage_level(episode: dict) -> str:
    level = str(episode.get("coverage_level") or "").lower()
    if level in {"high", "mid", "low"}:
        return level
    # 老数据缺字段时按 low 判更保守：画面证据是唯一可用证据。
    return "low" if episode.get("low_subtitle") else "high"


def _scene_has_subtitle(scene: dict) -> bool:
    lines = [str(line).strip() for line in scene.get("subtitle") or []]
    return any(lines) or bool(str(scene.get("asr_text") or "").strip())


def select_l1_scenes(episode: dict) -> list[dict]:
    """按 coverage_level 选出需要视觉观察的场景。"""

    scenes = [scene for scene in episode.get("scenes") or [] if isinstance(scene, dict)]
    level = _coverage_level(episode)
    if level == "high":
        return scenes[:HIGH_OPENING_SCENES]
    if level == "mid":
        return [scene for scene in scenes if not _scene_has_subtitle(scene)]
    return scenes


def _skip_reason(episode: dict) -> str:
    level = _coverage_level(episode)
    if level == "high":
        return "高字幕覆盖：无需补开场画面（无可选场景）"
    if level == "mid":
        return "中字幕覆盖：所有场景已有台词，无需 L1 补画面"
    return "无场景可做 L1 观察"


def _image_data_url(data: bytes, suffix: str) -> str:
    mime = "image/png" if suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def load_scene_frames(scene: dict, frames_dir: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """读取场景帧并转 data URL；缺失帧名单独返回，便于汇总告警。"""

    loaded: list[tuple[str, str]] = []
    missing: list[str] = []
    for raw_name in list(scene.get("frames") or [])[:MAX_FRAMES_PER_SCENE]:
        filename = Path(str(raw_name)).name
        path = frames_dir / filename
        if not filename or not path.is_file():
            missing.append(filename)
            continue
        try:
            loaded.append((filename, _image_data_url(path.read_bytes(), path.suffix)))
        except OSError as exc:
            logger.warning("读取帧失败 %s：%s", path, exc)
            missing.append(filename)
    return loaded, missing


def _subtitle_source(episode: dict) -> str | None:
    sources = episode.get("subtitle_sources") or []
    for candidate in ("cc", "ocr", "asr"):
        if candidate in sources:
            return candidate
    return None


def default_frames_dir(video_id) -> Path:
    return settings.data_dir / "work" / str(video_id) / "frames"


def run_l1(
    episode: dict,
    *,
    client,
    video_id,
    frames_dir: Path | None = None,
) -> L1Outcome:
    """逐场景调用视觉模型；任何「无帧/视觉不可用」都返回 skipped 而不是抛错。"""

    scenes = select_l1_scenes(episode)
    if not scenes:
        return L1Outcome(skipped=True, reason=_skip_reason(episode))

    frames_root = Path(frames_dir) if frames_dir is not None else default_frames_dir(video_id)
    try:
        ep = int(episode.get("ep") or 1)
    except (TypeError, ValueError):
        ep = 1
    source = _subtitle_source(episode)
    asr_pending = bool(episode.get("asr_pending_review"))

    cards: list[SceneCard] = []
    warnings: list[str] = []
    frames_available = False
    for scene in scenes:
        scene_id = str(scene.get("id") or "")
        frames, missing = load_scene_frames(scene, frames_root)
        if missing:
            warnings.append(f"{scene_id} 缺少帧文件：{', '.join(missing)}")
        if not frames:
            warnings.append(f"{scene_id} 无可用帧，已跳过 L1 观察")
            continue
        frames_available = True

        messages = build_l1_messages(
            scene,
            frames,
            ep=ep,
            subtitle_source=source,
            asr_pending_review=asr_pending,
        )
        try:
            card = chat_card(client, messages, SceneCard, context=f"{scene_id} 场景卡")
        except (ProviderError, CardValidationError) as exc:
            # 第一张卡就失败通常意味着端点不支持图片输入或服务不可用；
            # 后续场景失败多为模型输出间歇性波动，跳过该场景继续，不中止整集。
            if not cards:
                return L1Outcome(
                    skipped=True,
                    reason=f"L1 视觉模型不可用，已跳过画面分析：{exc}",
                    warnings=warnings,
                )
            warnings.append(f"{scene_id} L1 失败已跳过：{exc}")
            continue
        cards.append(card)

    if not cards:
        return L1Outcome(
            skipped=True,
            reason="无可用帧，L1 已跳过" if not frames_available else "L1 未产出可用场景卡",
            warnings=warnings,
        )
    return L1Outcome(cards=cards, warnings=warnings)
