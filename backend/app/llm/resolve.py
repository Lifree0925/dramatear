"""从 settings 表单行解析模型端点配置。

settings 表是单行配置（id=1）：默认槽位供 L1–L4 与 ASR 共用，
layer_overrides 中的层名（"L1".."L4"）覆盖默认槽位，ASR 槽位仅在
asr_base_url 有值时才启用。
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.model_service import ModelService
from app.models.settings import ModelSettings

_SETTINGS_ID = 1


@dataclass(frozen=True)
class EndpointConfig:
    base_url: str
    api_key: str
    model_name: str


def _text(value: object) -> str:
    """JSON 列可能存着 None/数字等脏值，统一收敛为字符串，避免上层拼接出错。"""
    return value if isinstance(value, str) else ""


def _load_row(db: Session) -> ModelSettings | None:
    return db.get(ModelSettings, _SETTINGS_ID)


def _defaults(row: ModelSettings | None) -> EndpointConfig:
    # 配置行不存在等同于尚未配置：各字段留空，由调用方抛 ConfigurationError。
    if row is None:
        return EndpointConfig(base_url="", api_key="", model_name="")
    return EndpointConfig(
        base_url=_text(row.default_base_url),
        api_key=_text(row.default_api_key),
        model_name=_text(row.default_model_name),
    )


def resolve_layer(db: Session, layer: str) -> EndpointConfig:
    """解析某一层（L1–L4）的端点配置；覆盖项缺失的字段回落默认槽。

    设置页的层覆盖允许只填模型名（同服务商分层升档是最常见场景），
    空字段回落到默认槽位，避免「换了模型名但 Base URL 为空」直接报错。
    """
    row = _load_row(db)
    defaults = _defaults(row)
    overrides = row.layer_overrides if row is not None else None
    if isinstance(overrides, dict):
        override = overrides.get(layer)
        if isinstance(override, dict):
            service_id = override.get("service_id")
            if isinstance(service_id, int) and not isinstance(service_id, bool):
                service = db.get(ModelService, service_id)
                if service is not None:
                    # 服务行自身保证三件套完整，不能再与默认槽拼字段
                    return EndpointConfig(
                        base_url=_text(service.base_url),
                        api_key=_text(service.api_key),
                        model_name=_text(service.model_name),
                    )
                return defaults
            return EndpointConfig(
                base_url=_text(override.get("base_url")) or defaults.base_url,
                api_key=_text(override.get("api_key")) or defaults.api_key,
                model_name=_text(override.get("model_name")) or defaults.model_name,
            )
    return defaults


def resolve_asr(db: Session) -> EndpointConfig:
    """解析 ASR 端点配置：asr_base_url 有值才使用 ASR 槽位，否则整体回落默认槽位。"""
    row = _load_row(db)
    if row is not None and _text(row.asr_base_url).strip():
        return EndpointConfig(
            base_url=_text(row.asr_base_url),
            api_key=_text(row.asr_api_key),
            model_name=_text(row.asr_model_name),
        )
    return _defaults(row)
