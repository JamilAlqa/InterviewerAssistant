from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://interviewer:interviewer@localhost:5432/interviewer"
    test_database_url: str = (
        "postgresql+asyncpg://interviewer:interviewer@localhost:5432/interviewer_test"
    )
    llm_provider: str = "anthropic"
    interview_model: str = "claude-haiku-5-5"
    scoring_model: str = "claude-haiku-5-5"
    ingest_model: str = "claude-haiku-5-5"
    embed_model: str = "BAAI/bge-large-en-v1.5"  # runs locally; Titan: amazon.titan-embed-text-v2:0
    aws_region: str = "us-east-1"


@lru_cache
def get_settings() -> Settings:
    return Settings()
