"""模型接入层：分层配置解析 + OpenAI 兼容 JSON 客户端。"""

from app.llm.client import LLMClient, image_data_url, image_part, normalize_base_url
from app.llm.errors import ConfigurationError, ProviderError
from app.llm.resolve import EndpointConfig, resolve_asr, resolve_layer

__all__ = [
    "ConfigurationError",
    "EndpointConfig",
    "LLMClient",
    "ProviderError",
    "image_data_url",
    "image_part",
    "normalize_base_url",
    "resolve_asr",
    "resolve_layer",
]
