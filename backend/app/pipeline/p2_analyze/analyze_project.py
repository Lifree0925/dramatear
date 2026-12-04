"""多集项目编排：逐集 L1/L2 复用单集执行函数，再聚合成项目级 L3/L4。

集级产物仍落在 work/{video_id}/cards/，与单集链路共用同一套断点续跑判断；
项目聚合产物单独落在 work/project_{id}/cards/，避免覆盖任何单集卡片。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.models.video import Video
from app.pipeline.p1_preprocess.preprocess import preprocess_video
from app.pipeline.p2_analyze import analyze as analyze_mod
from app.pipeline.p2_analyze._llm import CardValidationError
from app.pipeline.p2_analyze.char_anchors import (
    load_cached_anchors,
    load_known_characters,
    merge_into_registry,
    registry_path,
)
from app.pipeline.p2_analyze.provider import ConfigurationError, ProviderError

logger = logging.getLogger(__name__)

# 集级函数对单集链路给出的降级提示，多集时由编排层替换为逐集口径
_L2_MISSING_WARNING = "L2 未产出集卡，L3/L4 已跳过"


def project_work_dir(project_id) -> Path:
    return settings.data_dir / "work" / f"project_{project_id}"


def project_cards_dir(project_id) -> Path:
    return project_work_dir(project_id) / "cards"


def load_project_videos(db, project_id: int) -> list[Video]:
    """按集号升序取项目视频；未分配集号的排在最后，保持结果确定。"""

    return list(
        db.execute(
            select(Video)
            .where(Video.project_id == project_id)
            .order_by(Video.ep_no.is_(None), Video.ep_no, Video.id)
        ).scalars()
    )


def _read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _load_episode_safe(video) -> dict | None:
    try:
        return analyze_mod._load_episode(video.id)
    except analyze_mod.AnalyzeInputError:
        return None


def _l1_count(video_id) -> int:
    payload = _read_json(analyze_mod._work_dir(video_id) / "cards" / "l1.json")
    cards = payload.get("cards") if isinstance(payload, dict) else None
    return len(cards) if isinstance(cards, list) else 0


def _l1_character_names(video_id) -> list[str]:
    """读取集级 L1 卡的 who，聚合层用它约束 L3/L4 的角色称呼。"""

    payload = _read_json(analyze_mod._work_dir(video_id) / "cards" / "l1.json")
    cards = payload.get("cards") if isinstance(payload, dict) else None
    if not isinstance(cards, list):
        return []
    names: list[str] = []
    seen: set[str] = set()
    for card in cards:
        if not isinstance(card, dict):
            continue
        for raw in card.get("who") or []:
            name = str(raw).strip()
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


def _ensure_preprocessed(video, db) -> dict:
    """缺预处理产物时补跑；asr_missing 属于可降级状态，不在这里阻断。"""

    preprocess_video(video, force=False, db=db)
    video.status = "preprocessed"
    video.error = None
    if db is not None:
        db.commit()
    episode = _load_episode_safe(video)
    if episode is None:
        raise analyze_mod.AnalyzeInputError(
            f"视频 {video.id} 预处理后仍未产出 episodes.json"
        )
    return episode


def _project_data_card(project, ep_count: int) -> dict:
    data = analyze_mod._data_card(project)
    data["ep_count"] = ep_count
    data["total_episodes"] = ep_count
    return data


def _aggregate(
    project,
    project_id: int,
    l2_cards: list[dict],
    ep_count: int,
    snapshot_session,
    errors: list[dict],
    warnings: list[str],
    character_names: dict[int, list[str]] | None = None,
    progress=None,
) -> tuple[dict | None, dict | None]:
    """项目级 L3→L4；已落盘的层直接复用，失败只记录到 errors。"""

    cards_dir = project_cards_dir(project_id)
    cards_dir.mkdir(parents=True, exist_ok=True)

    arc_payload = _read_json(cards_dir / "l3.json")
    if arc_payload is None:
        if progress is not None:
            progress(phase="l3", message="生成弧卡 L3")
        try:
            cfg_l3 = analyze_mod.resolve_layer(snapshot_session, "L3")
            arc_card = analyze_mod.run_l3(
                l2_cards,
                client=analyze_mod.LLMClient(cfg_l3),
                character_names=character_names,
            )
            arc_payload = arc_card.model_dump(mode="json")
            analyze_mod._write_json(cards_dir / "l3.json", arc_payload)
        except ConfigurationError:
            raise
        except (CardValidationError, ProviderError) as exc:
            errors.append(analyze_mod._error_item("L3", exc))
        except Exception as exc:  # noqa: BLE001 单层失败不阻断汇总
            logger.exception("L3 执行异常")
            errors.append(analyze_mod._error_item("L3", exc))

    if progress is not None:
        progress(phase="l3", message="弧卡完成")

    if arc_payload is None:
        warnings.append("L3 未产出弧卡，L4 已跳过")

    show_payload = _read_json(cards_dir / "l4.json")
    if show_payload is None and arc_payload is not None:
        if progress is not None:
            progress(phase="l4", message="生成全剧卡 L4")
        try:
            cfg_l4 = analyze_mod.resolve_layer(snapshot_session, "L4")
            show_card = analyze_mod.run_l4(
                [arc_payload],
                l2_cards,
                client=analyze_mod.LLMClient(cfg_l4),
                data_card=_project_data_card(project, ep_count),
                character_names=character_names,
            )
            show_payload = show_card.model_dump(mode="json")
            analyze_mod._write_json(cards_dir / "l4.json", show_payload)
        except ConfigurationError:
            raise
        except (CardValidationError, ProviderError) as exc:
            errors.append(analyze_mod._error_item("L4", exc))
        except Exception as exc:  # noqa: BLE001
            logger.exception("L4 执行异常")
            errors.append(analyze_mod._error_item("L4", exc))

    if arc_payload is not None and progress is not None:
        progress(phase="l4", message="全剧卡完成")

    # 多集且集卡齐全时 partial 是数据事实，模型自评的降级标记不应覆盖它，
    # 否则完整项目报告会被标成「单集样本」。
    if ep_count >= 2 and len(l2_cards) == ep_count:
        for payload, filename in (
            (arc_payload, "l3.json"),
            (show_payload, "l4.json"),
        ):
            if isinstance(payload, dict) and payload.get("partial"):
                payload["partial"] = False
                analyze_mod._write_json(cards_dir / filename, payload)

    return arc_payload, show_payload


def analyze_project(
    project,
    db,
    snapshot_session,
    *,
    progress=None,
    review_gate=None,
    review_notes=None,
) -> dict:
    """对项目逐集跑 L1/L2，再聚合 L3/L4；返回项目级汇总并落盘。

    db 用于读取项目视频与补跑预处理；模型配置一律走 snapshot_session，
    保证项目任务与单集任务一样被任务创建时的配置快照隔离。
    review_notes 为打回意见（video_id -> [{scene_id, note}]），按集透传给 L1。
    """

    project_id = getattr(project, "id", None)
    if project_id is None:
        raise analyze_mod.AnalyzeInputError("项目记录缺少 id，无法执行多集拆解")

    videos = load_project_videos(db, project_id)
    if not videos:
        raise analyze_mod.AnalyzeInputError("项目还没有集，请先添加视频")

    errors: list[dict] = []
    warnings: list[str] = []
    l1_count = 0
    l2_cards: list[dict] = []
    # 聚合层看不到 L1 卡，这里逐集收集 who 供 L3/L4 约束角色称呼
    character_names: dict[int, list[str]] = {}
    registry = registry_path(project_id)

    if progress is not None:
        progress(ep_total=len(videos), phase="anchors", message="逐集拆解")

    for index, video in enumerate(videos, start=1):
        episode = _load_episode_safe(video)
        l2_path = analyze_mod._work_dir(video.id) / "cards" / "l2.json"
        # 断点续跑：预处理产物与集卡同时存在才算完成，崩溃恢复不重复计费。
        # 集号必须与项目集号一致：先做过单集拆解的视频集卡是 EP1，直接复用
        # 会让多集报告出现重复集号，需要按项目集号重跑该集。
        resumed = _read_json(l2_path) if episode is not None else None
        resumed_ep = resumed.get("ep") if isinstance(resumed, dict) else None
        if isinstance(resumed, dict) and (
            video.ep_no is None or resumed_ep == video.ep_no
        ):
            # 续跑集不再重建锚点；用已落盘的非空锚点回填注册表，否则项目
            # 中途崩溃重启后，后续集拿不到前面集已确定的角色键。
            cached_anchors = load_cached_anchors(video.id)
            if cached_anchors:
                merge_into_registry(
                    registry,
                    cached_anchors,
                    video.id,
                    resumed_ep if resumed_ep is not None else (video.ep_no or index),
                )
            l2_cards.append(resumed)
            l1_count += _l1_count(video.id)
            name_ep = (
                resumed_ep
                if isinstance(resumed_ep, int) and resumed_ep >= 1
                else (video.ep_no or index)
            )
            # 续跑不经过 analyze_episode_layers，历史 EP1 的 episodes.json
            # 也要在这里对齐，否则前端仍按旧 scene_id 查不到帧
            analyze_mod._apply_episode_number(video.id, name_ep)
            resumed_names = _l1_character_names(video.id)
            if resumed_names:
                character_names[name_ep] = resumed_names
            continue

        if episode is None:
            _ensure_preprocessed(video, db)

        # 项目视频的 ep_no 才是报告集号；P1 产物里的 EP1 不能带到多集报告。
        # 注册表角色作为已知锚点注入本集 L1：本集锚点提取不全时，前几集已
        # 确定的角色键仍可用来认人，避免续集主角退化成别名。
        layer = analyze_mod.analyze_episode_layers(
            video,
            snapshot_session,
            ep_no=video.ep_no if video.ep_no is not None else index,
            known_characters=load_known_characters(registry),
            progress=progress,
            review_gate=review_gate,
            review_notes=(review_notes or {}).get(video.id),
        )
        if layer.get("anchors"):
            merge_into_registry(
                registry,
                layer["anchors"],
                video.id,
                layer["ep"],
            )
        errors.extend(layer["errors"])
        for warning in layer["warnings"]:
            # 单集链路的「L3/L4 已跳过」在多集下不成立，由本层改写逐集口径
            if warning == _L2_MISSING_WARNING:
                continue
            warnings.append(warning)

        episode_names = _l1_character_names(video.id)
        if episode_names:
            character_names[layer["ep"]] = episode_names

        if layer["episode_card"] is not None:
            l2_cards.append(layer["episode_card"].model_dump(mode="json"))
            l1_count += len(layer["l1_outcome"].cards)
        else:
            warnings.append(f"EP{layer['ep']} 未产出集卡，已跳过该集聚合输入")

    if l2_cards:
        arc_payload, show_payload = _aggregate(
            project,
            project_id,
            l2_cards,
            len(videos),
            snapshot_session,
            errors,
            warnings,
            character_names=character_names or None,
            progress=progress,
        )
    else:
        arc_payload = None
        show_payload = None
        warnings.append("无可用集卡，L3/L4 已跳过")

    partial = (
        bool(show_payload.get("partial"))
        if isinstance(show_payload, dict)
        else True
    )
    return {
        "project_id": project_id,
        "ep_count": len(videos),
        "l1_count": l1_count,
        "l2_count": len(l2_cards),
        "l3": arc_payload is not None,
        "l4": show_payload is not None,
        "errors": errors,
        "warnings": warnings,
        "partial": partial,
    }
