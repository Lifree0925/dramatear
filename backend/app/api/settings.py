"""模型配置读写接口。

GET 永不返回 API Key 明文，只返回 has_api_key；PUT 中 Key 留空表示沿用旧值。
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import bootstrap_dir, settings
from app.core.database import get_db
from app.core.storage import schedule_storage, storage_state
from app.models.settings import ModelSettings
from app.schemas.settings import (
    EndpointIn,
    EndpointOut,
    ModelSettingsIn,
    ModelSettingsOut,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])

SETTINGS_ID = 1


def _get_or_create(db: Session) -> ModelSettings:
    row = db.get(ModelSettings, SETTINGS_ID)
    if row is None:
        row = ModelSettings(id=SETTINGS_ID)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _load_layers(raw: dict | None) -> dict[str, dict]:
    return raw if isinstance(raw, dict) else {}


def _merge_layers(existing: dict[str, dict], incoming: dict[str, EndpointIn]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for raw_key, endpoint in incoming.items():
        key = raw_key.strip()
        if not key:
            continue
        previous = existing.get(key)
        previous = previous if isinstance(previous, dict) else {}
        merged[key] = {
            "base_url": endpoint.base_url.strip(),
            "api_key": endpoint.api_key or str(previous.get("api_key") or ""),
            "model_name": endpoint.model_name.strip(),
        }
    return merged


def _endpoint_out(base_url: str, api_key: str, model_name: str) -> EndpointOut:
    return EndpointOut(
        base_url=base_url or "",
        model_name=model_name or "",
        has_api_key=bool(api_key),
    )


def _to_out(row: ModelSettings) -> ModelSettingsOut:
    layers = {
        key: _endpoint_out(
            str(item.get("base_url") or ""),
            str(item.get("api_key") or ""),
            str(item.get("model_name") or ""),
        )
        for key, item in _load_layers(row.layer_overrides).items()
        if isinstance(item, dict)
    }
    return ModelSettingsOut(
        default_model=_endpoint_out(
            row.default_base_url, row.default_api_key, row.default_model_name
        ),
        asr=_endpoint_out(row.asr_base_url, row.asr_api_key, row.asr_model_name),
        layer_overrides=layers,
        anchor_review=bool(row.anchor_review),
        updated_at=row.updated_at,
    )


@router.get("/model", response_model=ModelSettingsOut)
def get_model_settings(db: Session = Depends(get_db)) -> ModelSettingsOut:
    return _to_out(_get_or_create(db))


@router.put("/model", response_model=ModelSettingsOut)
def put_model_settings(
    payload: ModelSettingsIn, db: Session = Depends(get_db)
) -> ModelSettingsOut:
    row = _get_or_create(db)
    existing_layers = _load_layers(row.layer_overrides)

    row.default_base_url = payload.default_model.base_url.strip()
    row.default_model_name = payload.default_model.model_name.strip()
    if payload.default_model.api_key:
        row.default_api_key = payload.default_model.api_key

    row.asr_base_url = payload.asr.base_url.strip()
    row.asr_model_name = payload.asr.model_name.strip()
    if payload.asr.api_key:
        row.asr_api_key = payload.asr.api_key

    row.layer_overrides = _merge_layers(existing_layers, payload.layer_overrides)
    row.anchor_review = bool(payload.anchor_review)

    db.commit()
    db.refresh(row)
    return _to_out(row)

class StorageLocationIn(BaseModel):
    path: str


@router.get("/storage")
def get_storage_location() -> dict:
    return storage_state(bootstrap_dir)


@router.put("/storage")
def put_storage_location(payload: StorageLocationIn) -> dict:
    try:
        return schedule_storage(bootstrap_dir, settings.data_dir, payload.path)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
