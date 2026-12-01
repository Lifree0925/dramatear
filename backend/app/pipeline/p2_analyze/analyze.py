"""P2 编排入口：读 episodes.json → L1 → L2 → L3/L4 → 逐层落盘。

配置缺失属于硬错误，直接上抛给 API 返回 409；单层运行失败只记录到汇总 errors，
后续层按可用输入继续降级，保证「无帧仍能出 L2–L4 报告」的 V1 主路径。
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from app.core.config import settings
from app.pipeline.p2_analyze._llm import CardValidationError
from app.pipeline.p2_analyze.l1_scene import L1Outcome, run_l1
from app.pipeline.p2_analyze.l2_episode import L2InputError, run_l2
from app.pipeline.p2_analyze.l34_show import run_l3, run_l4
from app.pipeline.p2_analyze.provider import (
    ConfigurationError,
    EndpointConfig,
    LLMClient,
    ProviderError,
    resolve_layer,
)

logger = logging.getLogger(__name__)

CARD_FILENAMES = ("l1.json", "l2.json", "l3.json", "l4.json")


class AnalyzeInputError(RuntimeError):
    """预处理产物缺失或结构不完整，无法开始拆解。"""


def _work_dir(video_id) -> Path:
    return settings.data_dir / "work" / str(video_id)


def _load_episode(video_id) -> dict:
    path = _work_dir(video_id) / "episodes.json"
    if not path.is_file():
        raise AnalyzeInputError("尚未生成预处理结果，请先执行视频预处理")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AnalyzeInputError(f"预处理结果无法读取：{exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("scenes"), list):
        raise AnalyzeInputError("episodes.json 结构不完整，请重新执行预处理")
    return payload


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temp_path, path)


def _clear_cards(cards_dir: Path) -> None:
    for name in CARD_FILENAMES:
        (cards_dir / name).unlink(missing_ok=True)


def _episode_number(episode: dict) -> int:
    try:
        return int(episode.get("ep") or 1)
    except (TypeError, ValueError):
        return 1


def _official_synopsis(video) -> str | None:
    meta = getattr(video, "meta_json", None)
    if isinstance(meta, dict):
        for key in ("desc", "description", "caption", "title"):
            value = meta.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    title = str(getattr(video, "title", "") or "").strip()
    return title or None


def _data_card(video) -> dict:
    meta = getattr(video, "meta_json", None)
    return {
        "title": str(getattr(video, "title", "") or ""),
        "duration_s": getattr(video, "duration_s", None),
        "meta": meta if isinstance(meta, dict) else {},
    }


def _error_item(layer: str, exc: Exception) -> dict:
    if isinstance(exc, CardValidationError):
        kind = "validation"
    elif isinstance(exc, ProviderError):
        kind = "provider"
    elif isinstance(exc, (AnalyzeInputError, L2InputError)):
        kind = "input"
    else:
        kind = "unknown"
    return {"layer": layer, "kind": kind, "message": str(exc)[:2000]}


def _episode_with_number(episode: dict, ep_no) -> tuple[dict, int]:
    """按项目集号覆写 episodes.json 的集号与场景 ID。

    P1 预处理只写本集视角的 EP1（单集导入与项目导入共用同一实现），项目
    第 N 集的卡片若沿用 EP1 会让逐集节拍表把多集合并成一节；这里只改内存
    输入，不回写 P1 产物，保证单集链路完全不变。
    """

    if ep_no is None:
        return episode, _episode_number(episode)
    try:
        ep = int(ep_no)
    except (TypeError, ValueError):
        return episode, _episode_number(episode)
    if ep < 1:
        return episode, _episode_number(episode)

    adjusted = dict(episode)
    adjusted["ep"] = ep
    scenes: list = []
    for index, scene in enumerate(episode.get("scenes") or [], start=1):
        if isinstance(scene, dict):
            scenes.append({**scene, "id": f"EP{ep}-S{index}"})
        else:
            scenes.append(scene)
    adjusted["scenes"] = scenes
    return adjusted, ep


def analyze_episode_layers(video, db, *, ep_no=None) -> dict:
    """对单集执行 L1→L2 并落盘 cards/l1.json、l2.json。

    单集 analyze_video 与多集 analyze_project 共用这里，避免两份 L1/L2 编排
    漂移；调用方负责是否清空旧卡片。db 与 analyze_video 一致，只用于
    resolve_layer（项目任务传入快照伪 Session）。ep_no 仅项目编排使用。
    """

    video_id = getattr(video, "id", None)
    if video_id is None:
        raise AnalyzeInputError("视频记录缺少 id，无法定位预处理结果")

    episode, ep = _episode_with_number(_load_episode(video_id), ep_no)
    cards_dir = _work_dir(video_id) / "cards"
    cards_dir.mkdir(parents=True, exist_ok=True)

    errors: list[dict] = []
    warnings: list[str] = []
    l1_outcome = L1Outcome()
    episode_card = None

    # 文本层配置先解析：缺模型配置必须让 API 明确 409，而不是伪装成降级成功。
    cfg_l2: EndpointConfig = resolve_layer(db, "L2")
    client_l2 = LLMClient(cfg_l2)

    try:
        cfg_l1: EndpointConfig = resolve_layer(db, "L1")
        client_l1 = LLMClient(cfg_l1)
        l1_outcome = run_l1(episode, client=client_l1, video_id=video_id)
    except ConfigurationError:
        raise
    except CardValidationError as exc:
        errors.append(_error_item("L1", exc))
        l1_outcome = L1Outcome(skipped=True, reason="L1 场景卡校验失败，已按无场景卡降级")
        warnings.append("L1 场景卡输出未通过校验（已重试 1 次），L2 改走台词时间轴")
    except ProviderError as exc:
        errors.append(_error_item("L1", exc))
        l1_outcome = L1Outcome(skipped=True, reason=f"L1 视觉模型调用失败：{exc}")
    except Exception as exc:  # noqa: BLE001 单层失败不能阻断文本拆解
        logger.exception("L1 执行异常")
        errors.append(_error_item("L1", exc))
        l1_outcome = L1Outcome(skipped=True, reason=f"L1 执行异常：{exc}")

    warnings.extend(l1_outcome.warnings)
    _write_json(
        cards_dir / "l1.json",
        {
            "video_id": video_id,
            "ep": ep,
            "cards": [card.model_dump(mode="json") for card in l1_outcome.cards],
            "skipped": l1_outcome.skipped,
            "skip_reason": l1_outcome.reason,
            "warnings": l1_outcome.warnings,
        },
    )

    try:
        episode_card = run_l2(
            episode,
            l1_outcome.cards,
            client=client_l2,
            official_synopsis=_official_synopsis(video),
        )
    except ConfigurationError:
        raise
    except (CardValidationError, ProviderError, L2InputError) as exc:
        errors.append(_error_item("L2", exc))
    except Exception as exc:  # noqa: BLE001
        logger.exception("L2 执行异常")
        errors.append(_error_item("L2", exc))

    if episode_card is not None:
        _write_json(cards_dir / "l2.json", episode_card.model_dump(mode="json"))
    else:
        warnings.append("L2 未产出集卡，L3/L4 已跳过")

    return {
        "episode": episode,
        "ep": ep,
        "l1_outcome": l1_outcome,
        "episode_card": episode_card,
        "errors": errors,
        "warnings": warnings,
    }


def analyze_video(video, db) -> dict:
    """对单条视频执行四层拆解，返回汇总 dict 并落盘 cards/*.json。"""

    video_id = getattr(video, "id", None)
    if video_id is None:
        raise AnalyzeInputError("视频记录缺少 id，无法定位预处理结果")

    cards_dir = _work_dir(video_id) / "cards"
    cards_dir.mkdir(parents=True, exist_ok=True)
    _clear_cards(cards_dir)

    layer = analyze_episode_layers(video, db)
    episode = layer["episode"]
    ep = layer["ep"]
    l1_outcome: L1Outcome = layer["l1_outcome"]
    episode_card = layer["episode_card"]
    errors: list[dict] = list(layer["errors"])
    warnings: list[str] = list(layer["warnings"])
    arc_card = None
    show_card = None

    if episode_card is not None:
        try:
            cfg_l3: EndpointConfig = resolve_layer(db, "L3")
            arc_card = run_l3([episode_card], client=LLMClient(cfg_l3))
        except ConfigurationError:
            raise
        except (CardValidationError, ProviderError) as exc:
            errors.append(_error_item("L3", exc))
        except Exception as exc:  # noqa: BLE001
            logger.exception("L3 执行异常")
            errors.append(_error_item("L3", exc))

    if arc_card is not None:
        _write_json(cards_dir / "l3.json", arc_card.model_dump(mode="json"))
    elif episode_card is not None:
        warnings.append("L3 未产出弧卡，L4 已跳过")

    if arc_card is not None and episode_card is not None:
        try:
            cfg_l4: EndpointConfig = resolve_layer(db, "L4")
            show_card = run_l4(
                [arc_card],
                [episode_card],
                client=LLMClient(cfg_l4),
                data_card=_data_card(video),
            )
        except ConfigurationError:
            raise
        except (CardValidationError, ProviderError) as exc:
            errors.append(_error_item("L4", exc))
        except Exception as exc:  # noqa: BLE001
            logger.exception("L4 执行异常")
            errors.append(_error_item("L4", exc))

    if show_card is not None:
        _write_json(cards_dir / "l4.json", show_card.model_dump(mode="json"))

    partial = bool(show_card.partial) if show_card is not None else True
    summary = {
        "video_id": video_id,
        "ep": ep,
        "coverage_level": episode.get("coverage_level"),
        "l1_count": len(l1_outcome.cards),
        "l2_count": 1 if episode_card is not None else 0,
        "l3_count": 1 if arc_card is not None else 0,
        "l4_count": 1 if show_card is not None else 0,
        "l1_skipped": bool(l1_outcome.skipped),
        "l1_skip_reason": l1_outcome.reason,
        "partial": partial,
        "degraded_l2_dialogue_only": bool(l1_outcome.skipped and episode_card is not None),
        "errors": errors,
        "warnings": warnings,
        "cards_dir": str(cards_dir),
    }
    return summary
