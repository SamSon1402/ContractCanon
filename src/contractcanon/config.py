"""Runtime configuration. All knobs are env-overridable; nothing secret is hard-coded."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from .extract.llm_client import AnthropicClient, LLMClient, MockLLMClient


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CC_", env_file=".env", extra="ignore")

    provider: str = Field(default="mock", description="'anthropic' | 'mock'")
    model: str = "claude-sonnet-4-6"
    anthropic_api_key: str | None = None

    review_threshold: float = Field(default=0.80, ge=0, le=1)
    max_tokens: int = 2048
    temperature: float = 0.0

    def build_client(self) -> LLMClient:
        if self.provider == "anthropic":
            if not self.anthropic_api_key:
                raise RuntimeError("CC_ANTHROPIC_API_KEY is required for the anthropic provider")
            return AnthropicClient(
                model=self.model, api_key=self.anthropic_api_key,
                max_tokens=self.max_tokens, temperature=self.temperature,
            )
        return MockLLMClient()


@lru_cache
def get_settings() -> Settings:
    return Settings()
