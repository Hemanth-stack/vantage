"""
Vantage Core Configuration

All settings loaded from environment variables with sensible defaults.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings with environment variable support."""
    
    # Application
    app_name: str = "Vantage"
    debug: bool = False
    environment: str = "development"
    
    # Database
    database_url: str = "postgresql+asyncpg://vantage:vantage@localhost:5432/vantage"
    
    # Redis
    redis_url: str = "redis://localhost:6379/0"
    
    # API
    api_prefix: str = "/api/v1"
    
    # Datadog Integration
    datadog_api_key: str = ""
    datadog_app_key: str = ""
    datadog_site: str = "datadoghq.com"
    
    # AWS Integration
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "us-east-1"
    
    # GitHub Integration
    github_webhook_secret: str = ""
    
    # Ingestion Settings
    ingestion_interval_seconds: int = 300  # 5 minutes
    rate_limit_tokens_per_minute: int = 300
    
    # Retention Settings
    raw_span_retention_hours: int = 48
    bundle_retention_days: int = 90
    cost_aggregate_retention_days: int = 365
    
    # Compaction Settings
    compaction_interval_hours: int = 6
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()
