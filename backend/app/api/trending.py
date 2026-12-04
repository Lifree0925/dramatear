"""TikTok 短剧热播榜及本机会话配置接口。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.models.project import Project
from app.trending import cache
from app.trending.covers import (
    cover_path,
    ensure_cover,
    ensure_full_cover,
    full_cover_path,
)
from app.trending.cookies import (
    MAX_SESSION_BYTES,
    TrendingAuthError,
    has_session,
    import_session,
    remove_session,
)
from app.trending.download import create_download_job, get_download_job
from app.trending.scraper import TrendingFetchError, fetch_episodes, fetch_ranking

router = APIRouter(prefix="/api/trending", tags=["trending"])

_TITLE_MAX = 500
_ID_MAX = 100


class DownloadEpisode(BaseModel):
    ep: int = Field(ge=1)
    item_id: str = Field(min_length=1, max_length=_ID_MAX)
    author_unique_id: str = Field(min_length=1, max_length=200)


class DownloadRequest(BaseModel):
    drama_id: str = Field(min_length=1, max_length=_ID_MAX)
    title: str = Field(min_length=1, max_length=_TITLE_MAX)
    episodes: list[DownloadEpisode] = Field(min_length=1, max_length=10)
    # 前端先建空项目再带过来；为空时保持旧的未归属下载行为
    project_id: int | None = None

    @field_validator("episodes")
    @classmethod
    def unique_episode_numbers(cls, episodes: list[DownloadEpisode]) -> list[DownloadEpisode]:
        if len({episode.ep for episode in episodes}) != len(episodes):
            raise ValueError("下载集号不能重复")
        return episodes


def _call_upstream(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        return func(*args, **kwargs)
    except TrendingAuthError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except TrendingFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/session")
def get_session_status() -> dict[str, bool]:
    return {"configured": has_session()}


@router.post("/session", status_code=204)
def upload_session(file: UploadFile = File(...)) -> Response:
    try:
        import_session(file.file.read(MAX_SESSION_BYTES + 1))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail="无法保存会话，请检查数据目录权限") from exc
    return Response(status_code=204)


@router.delete("/session", status_code=204)
def delete_session() -> Response:
    try:
        remove_session()
    except OSError as exc:
        raise HTTPException(status_code=409, detail="无法移除会话，请检查数据目录权限") from exc
    return Response(status_code=204)


@router.get("/shortdrama")
def get_shortdrama(refresh: bool = False) -> dict[str, Any]:
    return _call_upstream(fetch_ranking, refresh=refresh)


def _ranking_cover_url(drama_id: str) -> str | None:
    # 签名地址可能已过期，但仍用于触发一次重下；这里忽略缓存 TTL 只为找到 URL
    ranking = cache.load_ranking(max_age=0)
    if not ranking:
        return None
    for item in ranking.get("items") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("drama_id") or "") == drama_id:
            cover = item.get("cover")
            return str(cover) if cover else None
    return None


def _cover_response(path: Path) -> FileResponse:
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/cover/{drama_id}")
def get_cover(drama_id: str) -> FileResponse:
    # 只接受纯数字 ID；int 归一化同时阻断 ../ 一类路径穿越写法
    try:
        normalized = str(int(drama_id))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="封面不可用") from exc

    path = cover_path(normalized)
    if path.is_file():
        return _cover_response(path)

    url = _ranking_cover_url(normalized)
    if url:
        generated = ensure_cover(normalized, url)
        if generated is not None and generated.is_file():
            return _cover_response(generated)

    # 预取线程可能在前面检查之后刚写完文件
    if path.is_file():
        return _cover_response(path)
    raise HTTPException(status_code=404, detail="封面不可用")


@router.get("/cover/{drama_id}/full")
def get_full_cover(drama_id: str) -> FileResponse:
    # 与缩略图一致：int 归一化同时阻断 ../ 一类路径穿越写法
    try:
        normalized = str(int(drama_id))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="原图不可用") from exc

    path = full_cover_path(normalized)
    if path.is_file():
        return _cover_response(path)

    url = _ranking_cover_url(normalized)
    if url:
        generated = ensure_full_cover(normalized, url)
        if generated is not None and generated.is_file():
            return _cover_response(generated)

    # 预取线程可能在前面检查之后刚写完文件
    if path.is_file():
        return _cover_response(path)
    raise HTTPException(status_code=404, detail="原图不可用")


@router.get("/shortdrama/{drama_id}/episodes")
def get_shortdrama_episodes(
    drama_id: str,
    first_item_id: str | None = None,
    author_unique_id: str | None = None,
) -> dict[str, Any]:
    return _call_upstream(
        fetch_episodes,
        drama_id,
        first_item_id=first_item_id,
        author_unique_id=author_unique_id,
    )


@router.post("/download", status_code=201)
def post_download(
    payload: DownloadRequest, db: Session = Depends(get_db)
) -> dict[str, str]:
    if payload.project_id is not None and db.get(Project, payload.project_id) is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    job_id = create_download_job(
        SessionLocal,
        payload.title,
        [episode.model_dump() for episode in payload.episodes],
        project_id=payload.project_id,
    )
    return {"job_id": job_id}


@router.get("/download/{job_id}")
def get_download(job_id: str) -> dict[str, Any]:
    job = get_download_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="下载任务不存在")
    return job
