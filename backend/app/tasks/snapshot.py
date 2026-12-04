"""任务级模型配置快照。

任务创建/重试时把 settings 表里的默认模型与分层覆盖整体复制进任务行，执行
期间只读快照。这样用户在任务跑动时改配置不会让同一任务前几层用旧服务商、
后几层用新服务商。
"""

from __future__ import annotations

import copy
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.llm.resolve import EndpointConfig
from app.models.settings import ModelSettings

_SETTINGS_ID = 1


def _text(value: object) -> str:
    """JSON 列可能存着 None/数字等脏值，统一收敛为字符串。"""
    return value if isinstance(value, str) else ""


def capture_model_snapshot(db: Session) -> dict:
    """读取当前模型配置并返回可 JSON 序列化的快照。"""
    row = db.get(ModelSettings, _SETTINGS_ID)
    overrides = row.layer_overrides if row is not None else None

    return {
        "base_url": _text(row.default_base_url) if row is not None else "",
        "api_key": _text(row.default_api_key) if row is not None else "",
        "model_name": _text(row.default_model_name) if row is not None else "",
        # 深拷贝：快照不能再引用设置行的可变 JSON 对象
        "layer_overrides": copy.deepcopy(overrides if isinstance(overrides, dict) else {}),
        # 锚点确认开关属于任务执行语义，和模型配置一样按任务创建时固化，
        # 避免跑到一半改设置导致同一任务前后集行为不一致。
        "anchor_review": bool(getattr(row, "anchor_review", False))
        if row is not None
        else False,
    }


def endpoint_from_snapshot(snapshot: dict | None, layer: str) -> EndpointConfig:
    """按层从快照构造端点配置；层覆盖优先，且不回落默认槽位。

    覆盖项只填部分字段时保持为空，与 resolve_layer 的语义一致：跨服务商
    拼接 Base URL/Key 会导致难以排查的鉴权失败。
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    overrides = snapshot.get("layer_overrides")
    if isinstance(overrides, dict):
        override = overrides.get(layer)
        if isinstance(override, dict):
            return EndpointConfig(
                base_url=_text(override.get("base_url")),
                api_key=_text(override.get("api_key")),
                model_name=_text(override.get("model_name")),
            )
    return EndpointConfig(
        base_url=_text(snapshot.get("base_url")),
        api_key=_text(snapshot.get("api_key")),
        model_name=_text(snapshot.get("model_name")),
    )


class SnapshotSettingsSession:
    """只读伪 Session，仅实现 P2 的 resolve_layer 所需的 get()。

    analyze_video 内部固定调用 resolve_layer(db, layer)，而 P2 不允许改动。
    这里给它一个由快照合成的 settings 行：P2 照常解析出 EndpointConfig，
    但读不到真实 settings 表，任务执行因此被快照隔离。
    """

    def __init__(self, snapshot: dict | None) -> None:
        snapshot = snapshot if isinstance(snapshot, dict) else {}
        overrides = snapshot.get("layer_overrides")
        self._row = SimpleNamespace(
            default_base_url=_text(snapshot.get("base_url")),
            default_api_key=_text(snapshot.get("api_key")),
            default_model_name=_text(snapshot.get("model_name")),
            # 快照只固化模型配置；ASR 槽位不在任务执行期使用
            asr_base_url="",
            asr_api_key="",
            asr_model_name="",
            layer_overrides=copy.deepcopy(overrides if isinstance(overrides, dict) else {}),
            # analyze 通过 db.get(ModelSettings, 1) 读取开关，快照必须带同名字段
            anchor_review=bool(snapshot.get("anchor_review", False)),
        )

    def get(self, entity, ident=None, **_kwargs):
        if entity is ModelSettings and ident in (None, _SETTINGS_ID):
            return self._row
        return None
