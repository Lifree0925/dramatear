"""P3/P4 接口：生成拆解报告并入库，以及爆款库列表/详情/检索。

生成端点用同步 def，长任务交给线程池；卡片缺失时自动补跑 P2，
模型未配置按契约返回 409 中文提示，便于前端跳转设置页。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import Text, cast, delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.card import Card
from app.models.debt import Debt
from app.models.hook import Hook
from app.models.show import Show
from app.models.video import Video
from app.pipeline.p2_analyze.analyze import (
    AnalyzeInputError,
    ConfigurationError,
    ProviderError,
    analyze_video,
)
from app.pipeline.p2_analyze.schemas import HOOK_CATEGORIES
from app.pipeline.p3_render.render import (
    DEFAULT_REPORT_TEMPLATE,
    load_cards,
    render_report,
)
from app.pipeline.p4_library.library import build_show, ensure_default_template

logger = logging.getLogger(__name__)

router = APIRouter(tags=["reports"])

_HOOK_ORDER = {category: index for index, category in enumerate(HOOK_CATEGORIES)}


def _cards_dir(video_id: int) -> Path:
    return settings.data_dir / "work" / str(video_id) / "cards"


def _cards_ready(video_id: int) -> bool:
    """L2 集卡是报告的最小可用产物；只有 L1 残片时仍视为未拆解完成。"""

    return (_cards_dir(video_id) / "l2.json").is_file()


def _episode_info(video_id: int) -> dict:
    path = settings.data_dir / "work" / str(video_id) / "episodes.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _report_meta(video: Video, episode: dict) -> dict:
    meta = dict(video.meta_json) if isinstance(video.meta_json, dict) else {}
    meta["title"] = str(video.title or meta.get("title") or "").strip()
    meta["duration_s"] = video.duration_s
    if episode:
        meta["subtitle_sources"] = episode.get("subtitle_sources") or []
        meta["coverage_level"] = episode.get("coverage_level")
        meta["asr_pending_review"] = bool(episode.get("asr_pending_review"))
        meta["ep"] = episode.get("ep")
    return meta


def _partial(cards: dict) -> bool:
    for layer in ("l4", "l3"):
        payload = cards.get(layer)
        if isinstance(payload, dict) and isinstance(payload.get("partial"), bool):
            return payload["partial"]
    return True


def _like_pattern(keyword: str) -> str:
    escaped = (
        keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    return f"%{escaped}%"


def _search_show_ids(db: Session, keyword: str) -> list[int]:
    pattern = _like_pattern(keyword)
    ids: set[int] = set(
        db.execute(
            select(Show.id).where(
                or_(
                    Show.title.like(pattern, escape="\\"),
                    Show.account.like(pattern, escape="\\"),
                )
            )
        ).scalars()
    )
    ids.update(
        db.execute(
            select(Hook.show_id).where(Hook.category.like(pattern, escape="\\"))
        ).scalars()
    )
    # cards.data_json 以 UTF-8 原文存 JSON（见 models/card.py），中文可直接 LIKE。
    ids.update(
        db.execute(
            select(Card.show_id).where(
                cast(Card.data_json, Text).like(pattern, escape="\\")
            )
        ).scalars()
    )
    return sorted(ids)


def _hooks_by_show(db: Session, show_ids: list[int]) -> dict[int, list[str]]:
    buckets: dict[int, list[str]] = {show_id: [] for show_id in show_ids}
    if not show_ids:
        return buckets
    rows = db.execute(
        select(Hook.show_id, Hook.category)
        .where(Hook.show_id.in_(show_ids))
        .distinct()
    ).all()
    for show_id, category in rows:
        if category in _HOOK_ORDER and category not in buckets[show_id]:
            buckets[show_id].append(category)
    for categories in buckets.values():
        categories.sort(key=lambda category: _HOOK_ORDER[category])
    return buckets


def _engines_by_show(db: Session, show_ids: list[int]) -> dict[int, list[str]]:
    buckets: dict[int, list[str]] = {show_id: [] for show_id in show_ids}
    if not show_ids:
        return buckets
    rows = db.execute(
        select(Card.show_id, Card.data_json).where(
            Card.show_id.in_(show_ids), Card.layer == "L4"
        )
    ).all()
    for show_id, data in rows:
        if not isinstance(data, dict):
            continue
        for item in data.get("engines") or []:
            if not isinstance(item, dict):
                continue
            engine = str(item.get("engine") or "").strip()
            if engine and engine not in buckets[show_id]:
                buckets[show_id].append(engine)
    return buckets


def _summary(show: Show, hook_categories: list[str], engines: list[str]) -> dict:
    return {
        "id": show.id,
        "title": show.title,
        "account": show.account,
        # 单集报告为 NULL；项目报告用它区分归属与前端跳转
        "project_id": show.project_id,
        "partial": bool(show.partial),
        "review_status": show.review_status,
        "hook_categories": hook_categories,
        "engines": engines,
        "created_at": show.created_at,
    }


@router.post("/api/videos/{video_id}/report")
def generate_report(video_id: int, db: Session = Depends(get_db)) -> dict:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="视频不存在")

    if not _cards_ready(video_id):
        try:
            analyze_video(video, db)
        except ConfigurationError as exc:
            logger.warning("报告生成被拒绝：模型配置不可用（%s）", exc)
            raise HTTPException(status_code=409, detail="请先在设置页配置模型服务") from exc
        except AnalyzeInputError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=f"模型服务调用失败：{exc}") from exc

    cards = load_cards(_cards_dir(video_id))
    if not isinstance(cards.get("l2"), (dict, list)) or not cards.get("l2"):
        raise HTTPException(
            status_code=409,
            detail="拆解未产出可用卡片，请检查预处理结果与模型配置后重试",
        )

    episode = _episode_info(video_id)
    meta = _report_meta(video, episode)
    partial = _partial(cards)
    template = ensure_default_template(db)
    report = render_report(
        video,
        cards,
        meta,
        partial,
        template_text=template.render_template or DEFAULT_REPORT_TEMPLATE,
    )
    show = build_show(video, cards, report, db)
    return {
        "show_id": show.id,
        "report": show.report_md,
        "partial": bool(show.partial),
        "title": show.title,
    }


@router.get("/api/shows")
def list_shows(
    q: str | None = None, status: str = "approved", db: Session = Depends(get_db)
) -> list[dict]:
    # 默认只给已入库的爆款库；status=pending 查报告过渡层，status=all 查全部
    if status not in ("approved", "pending", "all"):
        raise HTTPException(
            status_code=422, detail="status 只能是 approved、pending 或 all"
        )
    keyword = (q or "").strip()
    statement = select(Show)
    if status != "all":
        statement = statement.where(Show.review_status == status)
    if keyword:
        show_ids = _search_show_ids(db, keyword)
        if not show_ids:
            return []
        statement = statement.where(Show.id.in_(show_ids))
    shows = list(db.execute(statement.order_by(Show.id.desc())).scalars())
    show_ids = [show.id for show in shows]
    hooks = _hooks_by_show(db, show_ids)
    engines = _engines_by_show(db, show_ids)
    return [
        _summary(show, hooks.get(show.id, []), engines.get(show.id, []))
        for show in shows
    ]


@router.get("/api/shows/{show_id}")
def get_show(show_id: int, db: Session = Depends(get_db)) -> dict:
    show = db.get(Show, show_id)
    if show is None:
        raise HTTPException(status_code=404, detail="爆款库记录不存在")
    return {
        "id": show.id,
        "title": show.title,
        "account": show.account,
        "project_id": show.project_id,
        "meta": show.meta_json if isinstance(show.meta_json, dict) else {},
        "partial": bool(show.partial),
        "review_status": show.review_status,
        "report": show.report_md,
        "created_at": show.created_at,
    }


@router.post("/api/shows/{show_id}/approve")
def approve_show(show_id: int, db: Session = Depends(get_db)) -> dict:
    show = db.get(Show, show_id)
    if show is None:
        raise HTTPException(status_code=404, detail="爆款库记录不存在")

    # 幂等：重复审核通过不报错，前端双击或重试都安全
    if show.review_status != "approved":
        show.review_status = "approved"
        db.commit()
    return {"id": show.id, "review_status": "approved"}


@router.post("/api/shows/{show_id}/reject", status_code=204)
def reject_show(show_id: int, db: Session = Depends(get_db)) -> Response:
    show = db.get(Show, show_id)
    if show is None:
        raise HTTPException(status_code=404, detail="爆款库记录不存在")

    # 模型没有定义 relationship cascade，这里显式清理从属行，避免残留孤儿数据
    db.execute(delete(Card).where(Card.show_id == show.id))
    db.execute(delete(Hook).where(Hook.show_id == show.id))
    db.execute(delete(Debt).where(Debt.show_id == show.id))
    db.delete(show)
    db.commit()
    # work 目录产物保留，用户之后还能重新拆解生成报告
    return Response(status_code=204)
