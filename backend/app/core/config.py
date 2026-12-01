"""应用配置：从环境变量读取，Windows 正式环境由 Tauri 注入。"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """本地应用配置。"""

    model_config = SettingsConfigDict(env_prefix="DT_")

    # 用户数据目录；Windows 正式环境由 Tauri 传入
    data_dir: Path = Path.home() / ".local" / "share" / "dramatear"
    # 仅监听回环地址，不允许 0.0.0.0
    host: str = "127.0.0.1"
    # 默认端口；Tauri 侧可注入动态空闲端口
    port: int = 8870
    # 会话令牌：为空则启动时自动生成；浏览器开发模式由 run_dev.sh 固定为 dev-token-local
    auth_token: str = ""
    # sidecar 模式：启动时自动执行数据库迁移
    migrate_on_start: bool = False

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.data_dir / 'dramatear.db'}"


settings = Settings()
