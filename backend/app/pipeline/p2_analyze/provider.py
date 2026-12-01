"""P2 拆解层对模型接入层（app/llm）的统一入口。

并行开发期的占位实现已随 app.llm 就绪移除；保留本薄层让 P2 各模块
不直接依赖 app.llm 的内部结构，接入层演进时改动集中在此处。
"""

from app.llm.client import LLMClient
from app.llm.errors import ConfigurationError, ProviderError
from app.llm.resolve import EndpointConfig, resolve_layer

__all__ = [
    "ConfigurationError",
    "EndpointConfig",
    "LLMClient",
    "ProviderError",
    "resolve_layer",
]
