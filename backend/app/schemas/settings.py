"""模型配置 API 模型。

api_key 只出现在请求模型中：响应模型仅返回 has_api_key，避免明文回传。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EndpointIn(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    base_url: str = ""
    # 留空表示沿用已保存的 Key；接口不允许通过 GET 读取明文
    api_key: str | None = None
    model_name: str = ""


class EndpointOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    base_url: str
    model_name: str
    has_api_key: bool


class ModelSettingsIn(BaseModel):
    default_model: EndpointIn = Field(default_factory=EndpointIn)
    asr: EndpointIn = Field(default_factory=EndpointIn)
    layer_overrides: dict[str, EndpointIn] = Field(default_factory=dict)
    anchor_review: bool = False


class ModelSettingsOut(BaseModel):
    default_model: EndpointOut
    asr: EndpointOut
    layer_overrides: dict[str, EndpointOut]
    anchor_review: bool = False
    updated_at: datetime | None = None
