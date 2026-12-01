"""模型接入层的异常类型。

调用方按类型区分：配置缺失可直接提示用户补配，上游失败则进入任务重试/告警。
"""


class ConfigurationError(Exception):
    """模型配置缺失或不完整（例如 Base URL、API Key、模型名为空）。"""


class ProviderError(Exception):
    """上游模型服务失败：4xx/5xx、超时重试耗尽、响应结构或 schema 校验不通过。"""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        # 上游 HTTP 状态码；超时/网络错误/解析失败时为 None
        self.status_code = status_code
