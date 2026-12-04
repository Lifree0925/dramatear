"""L1 场景卡调用器：多模态逐场景观察。

L1 成本与收益按 coverage_level 分档（开发文档 6.2）：
high 只补首集前 3 场景，mid 只补无台词场景，low 每场景必做。
无帧或视觉模型不可用时返回空列表并标记 l1_skipped，由 L2 走台词降级。
"""

from __future__ import annotations

import base64
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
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
MAX_ANCHOR_REFS = 3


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


def _load_anchor_frames(
    anchors: list[dict], frames_dir: Path
) -> tuple[list[tuple[str, str]], list[str]]:
    """加载锚点参照帧，每个角色最多 1 帧、总量封顶 3 帧以控制 token。

    项目注册表的锚点携带 ref_video_id，参照帧属于来源视频目录；缺该字段
    的本集锚点仍按当前集目录读取。同名帧按先到先得，保证本集锚点优先。
    """

    loaded: list[tuple[str, str]] = []
    missing: list[str] = []
    seen: set[str] = set()
    for anchor in anchors:
        if len(loaded) >= MAX_ANCHOR_REFS:
            break
        if not isinstance(anchor, dict):
            continue
        filename = Path(str(anchor.get("ref_frame") or "")).name
        if not filename or filename in seen:
            continue
        seen.add(filename)
        ref_video_id = anchor.get("ref_video_id")
        if ref_video_id is not None:
            path = default_frames_dir(ref_video_id) / filename
        else:
            path = frames_dir / filename
        if not path.is_file():
            missing.append(filename)
            continue
        try:
            loaded.append((filename, _image_data_url(path.read_bytes(), path.suffix)))
        except OSError as exc:
            logger.warning("读取锚点参照帧失败 %s：%s", path, exc)
            missing.append(filename)
    return loaded, missing


def _run_scene_task(
    index: int,
    client,
    scene_id: str,
    messages: list[dict],
) -> tuple[int, SceneCard | None, str | None]:
    """工作线程只返回结果元组，不触碰共享 warnings；合并交给主线程。"""

    try:
        card = chat_card(client, messages, SceneCard, context=f"{scene_id} 场景卡")
    except (ProviderError, CardValidationError) as exc:
        return index, None, str(exc)
    return index, card, None


def run_l1(
    episode: dict,
    *,
    client,
    video_id,
    frames_dir: Path | None = None,
    anchors: list[dict] | None = None,
    on_scene_done: Callable[[int, int], None] | None = None,
    review_notes: list[dict] | None = None,
) -> L1Outcome:
    """逐场景调用视觉模型；任何「无帧/视觉不可用」都返回 skipped 而不是抛错。

    anchors 为角色锚点库（char_key/desc/ref_frame，项目注册表条目可带
    ref_video_id 指向来源视频）；参照帧缺失只记 warning，不影响该场景原有的
    L1 观察。review_notes 是本集打回意见（[{scene_id, note}]）：命中场景在
    既有消息末尾追加一条意见，未命中场景的消息保持不变。

    帧加载与消息组装先串行完成，再按 settings.l1_concurrency 并发调用模型：
    单场景 40-90 秒的思考耗时下，串行跑完一集要 5-7 分钟。
    """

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

    notes_by_scene: dict[str, str] = {}
    for note in review_notes or []:
        if not isinstance(note, dict):
            continue
        scene_id = str(note.get("scene_id") or "")
        text = str(note.get("note") or "").strip()
        if scene_id and text:
            notes_by_scene[scene_id] = text

    warnings: list[str] = []
    frames_available = False
    anchor_images: list[tuple[str, str]] = []
    if anchors:
        anchor_images, anchor_missing = _load_anchor_frames(anchors, frames_root)
        if anchor_missing:
            warnings.append(f"角色锚点参照帧缺失：{', '.join(anchor_missing)}")
        if not anchor_images:
            # 参照图全部不可用时不能连文字锚点一起丢，否则跨场景认人直接退化
            warnings.append("角色锚点参照帧均不可用，L1 已降级为纯文本锚点")

    # 本地帧读取没有并发收益，先串行完成并保留逐场景缺失告警；
    # 同时让工作线程只做纯模型调用，不共享文件与 warnings 状态。
    prepared: list[tuple[str, list[dict]]] = []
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
            anchors=anchors or None,
            anchor_frames=anchor_images or None,
        )
        note = notes_by_scene.get(scene_id)
        if note:
            # 意见只追加在最后，避免打乱参照帧/场景帧的既有顺序。
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"人工审核意见：{note}。请重新观察本场景，"
                        "按该意见修正画面描述与人物识别。"
                    ),
                }
            )
        prepared.append((scene_id, messages))

    workers = settings.l1_concurrency if settings.l1_concurrency > 0 else 1
    workers = min(workers, len(prepared))
    results: list[tuple[int, SceneCard | None, str | None]] = []
    if workers <= 1:
        # 单场景或显式关闭并发时不承担线程池开销
        for index, (scene_id, messages) in enumerate(prepared):
            results.append(_run_scene_task(index, client, scene_id, messages))
            if on_scene_done is not None:
                on_scene_done(index + 1, len(prepared))
    else:
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_run_scene_task, index, client, scene_id, messages)
                for index, (scene_id, messages) in enumerate(prepared)
            ]
            # 完成顺序取决于响应快慢，组装前必须按提交序号恢复场景顺序；
            # 进度回调也只在主线程按完成数触发，避免工作线程共享状态。
            completed = 0
            for future in as_completed(futures):
                results.append(future.result())
                completed += 1
                if on_scene_done is not None:
                    on_scene_done(completed, len(prepared))
        results.sort(key=lambda item: item[0])
        logger.info(
            "L1 场景并发完成：场景数=%d 并发度=%d 耗时=%.1fs",
            len(prepared),
            workers,
            time.monotonic() - started,
        )

    cards: list[SceneCard] = []
    for index, card, error in results:
        scene_id = prepared[index][0]
        if error is not None:
            # 第一张卡就失败通常意味着端点不支持图片输入或服务不可用；
            # 与串行版一致整体跳过；后续场景失败跳过该场景继续，不中止整集。
            if not cards:
                return L1Outcome(
                    skipped=True,
                    reason=f"L1 视觉模型不可用，已跳过画面分析：{error}",
                    warnings=warnings,
                )
            warnings.append(f"{scene_id} L1 失败已跳过：{error}")
            continue
        cards.append(card)

    if not cards:
        return L1Outcome(
            skipped=True,
            reason="无可用帧，L1 已跳过" if not frames_available else "L1 未产出可用场景卡",
            warnings=warnings,
        )
    return L1Outcome(cards=cards, warnings=warnings)
