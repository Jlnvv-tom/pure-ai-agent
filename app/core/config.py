"""应用配置。

所有配置集中在 Settings，通过环境变量 / .env 注入，启动时校验必填项。
"""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ===== 应用 =====
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_env: str = "development"
    log_level: str = "INFO"

    # ===== MongoDB =====
    mongo_uri: str = "mongodb://mongo:27017"
    mongo_db_name: str = "pure_ai"

    # ===== LLM =====
    llm_provider: str = "openai"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.7
    llm_max_tokens: int = 1024
    llm_request_timeout: int = 60

    # ===== 对话 =====
    max_history_messages: int = 20
    system_prompt: str = ""

    @field_validator("llm_api_key")
    @classmethod
    def _api_key_required(cls, v: str) -> str:
        if not v:
            raise ValueError(
                "LLM_API_KEY 不能为空，请在 .env 或环境变量中配置（参考 .env.example）"
            )
        return v

    @field_validator("max_history_messages")
    @classmethod
    def _positive_history(cls, v: int) -> int:
        if v < 1:
            raise ValueError("MAX_HISTORY_MESSAGES 必须 >= 1")
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    """单例 Settings，避免重复读取 .env。"""
    return Settings()
