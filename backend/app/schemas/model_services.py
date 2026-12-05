"""模型服务库 API 模型；api_key 只进不出。"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ModelServiceCreateIn(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    base_url: str = ""
    api_key: str = ""
    model_name: str = ""
    set_default: bool = False


class ModelServiceUpdateIn(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    base_url: str = ""
    # 留空沿用旧 Key
    api_key: str | None = None
    model_name: str = ""


class ModelServiceOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: int
    base_url: str
    model_name: str
    has_api_key: bool
    is_default: bool
    is_verified: bool
    last_test_error: str | None = None
    created_at: datetime


class ModelServiceCreateOut(BaseModel):
    ok: bool
    service: ModelServiceOut | None = None
    error: str | None = None


class ModelServiceUpdateOut(BaseModel):
    ok: bool
    verified: bool
    error: str | None = None


class ModelServiceTestOut(BaseModel):
    ok: bool
    latency_ms: int | None = None
    model: str | None = None
    error: str | None = None


class ModelServiceDefaultOut(BaseModel):
    ok: bool
    service: ModelServiceOut
