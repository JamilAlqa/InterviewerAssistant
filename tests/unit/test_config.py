from app.config import Settings


def test_settings_defaults():
    s = Settings(_env_file=None)
    assert s.llm_provider == "anthropic"
    assert s.interview_model == s.scoring_model == s.ingest_model == "claude-haiku-5-5"
    assert s.embed_model == "amazon.titan-embed-text-v2:0"
    assert s.aws_region == "us-east-1"
    assert s.database_url.startswith("postgresql+asyncpg://")
    assert s.test_database_url.startswith("postgresql+asyncpg://")
