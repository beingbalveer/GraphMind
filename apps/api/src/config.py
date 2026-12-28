import os
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve root repository directory (/Users/balveerd/Documents/AI/GraphMind)
ROOT_DIR = Path(__file__).resolve().parents[2]
ROOT_ENV = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """
    Application-wide type-safe settings loaded from environment variables and root .env file.
    """

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server configuration
    ENVIRONMENT: str = Field(default="development", description="Application runtime environment")
    LOG_LEVEL: str = Field(default="info", description="Logging verbosity level")
    HOST: str = Field(default="0.0.0.0", description="API bind host")
    PORT: int = Field(default=8300, description="API bind port")
    FRONTEND_URL: str = Field(default="http://localhost:3300", description="Next.js frontend URL")
    CORS_ORIGINS: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:3300",
            "http://127.0.0.1:3300",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        description="Allowed CORS origins (strictly restricted when credentials enabled)",
    )

    # Authentication & Security configuration
    JWT_SECRET_KEY: str = Field(
        default="dev-secret-change-in-production-min-32-chars-long",
        description="Secret key for signing access & refresh JWT tokens",
    )
    JWT_ALGORITHM: str = Field(default="HS256", description="JWT signing algorithm")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=60, description="Access token expiration time in minutes"
    )
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=30, description="Refresh token expiration time in days"
    )
    GOOGLE_CLIENT_ID: Optional[str] = Field(
        default=None, description="Google OAuth 2.0 Web Client ID"
    )
    SSO_CALLBACK_BASE_URL: Optional[str] = Field(
        default=None,
        description="Public origin used for SSO callback URLs (defaults to FRONTEND_URL)",
    )
    SSO_STATE_TTL_SECONDS: int = Field(
        default=600, ge=60, le=3600, description="SSO authorization flow state lifetime"
    )
    SSO_CLOCK_SKEW_SECONDS: int = Field(
        default=60, ge=0, le=300, description="Allowed clock skew for SAML assertions"
    )

    # AI Provider configuration
    DEFAULT_PROVIDER: str = Field(default="gemini", description="Default AI provider")
    DEFAULT_MODEL: str = Field(default="gemini-2.5-flash", description="Default foundation model")
    GEMINI_API_KEY: Optional[str] = Field(default=None, description="Google Gemini API Key")
    GOOGLE_API_KEY: Optional[str] = Field(default=None, description="Google Cloud API Key alias")
    OPENAI_API_KEY: Optional[str] = Field(default=None, description="OpenAI API Key")
    ANTHROPIC_API_KEY: Optional[str] = Field(default=None, description="Anthropic API Key")
    DEEPSEEK_API_KEY: Optional[str] = Field(default=None, description="DeepSeek API Key")
    OLLAMA_BASE_URL: str = Field(
        default="http://localhost:11434/v1", description="Ollama API Base URL"
    )

    # Database configuration
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://balveerd:1234@localhost:5432/graphmind",
        description="PostgreSQL connection string",
    )
    REPLICA_DATABASE_URL: Optional[str] = Field(
        default=None,
        description="Optional read-replica PostgreSQL connection string; falls back to DATABASE_URL when unset",
    )
    REDIS_URL: Optional[str] = Field(default=None, description="Redis connection string")

    ROADMAP_MAX_MODEL_CALLS: int = Field(default=120, ge=1)
    ROADMAP_MAX_SEARCHES: int = Field(default=20, ge=1)
    ROADMAP_MAX_FETCHES: int = Field(default=40, ge=1)
    ROADMAP_MAX_REPAIRS: int = Field(default=3, ge=1)
    ROADMAP_COMPOSE_BATCH_SIZE: int = Field(
        default=6,
        ge=1,
        le=20,
        description="Max topics composed per topic-details call; smaller batches reduce exact-ID\n        grounding failures and are cheaper to retry than one large ~40KB response.",
    )
    ROADMAP_MAX_ACTIVE_SECONDS: int = Field(default=3600, ge=1)
    ROADMAP_LEASE_SECONDS: int = Field(default=60, ge=2)
    ROADMAP_HEARTBEAT_SECONDS: int = Field(default=15, ge=1)
    ROADMAP_WORKER_SLOTS: int = Field(default=2, ge=1)
    # Compliance: immutable audit log and optional per-workspace CMEK
    AUDIT_LOG_ENABLED: bool = Field(
        default=True,
        description="Append tamper-evident audit log entries for workspace mutations and security events.",
    )
    CMEK_ENABLED: bool = Field(
        default=False,
        description="Globally allow workspaces to enable customer-managed envelope encryption.",
    )
    CMEK_PROVIDER: str = Field(
        default="local",
        description="Default CMEK key provider: local, aws_kms, or gcp_kms.",
    )
    CMEK_LOCAL_MASTER_KEY: Optional[str] = Field(
        default=None,
        description="32-byte local master key encoded as base64 or 64-character hex.",
    )
    CMEK_AWS_KMS_KEY_ID: Optional[str] = Field(
        default=None, description="AWS KMS key id or ARN used to wrap workspace DEKs."
    )
    CMEK_AWS_REGION: Optional[str] = Field(
        default=None, description="AWS region for the AWS KMS key provider."
    )
    CMEK_GCP_KMS_KEY_NAME: Optional[str] = Field(
        default=None,
        description="GCP Cloud KMS crypto key resource name used to wrap workspace DEKs.",
    )

    ROADMAP_REFERENCE_DIR: str = Field(default="data/storage/roadmap")
    ROADMAP_SEARCH_MODEL: str = Field(default="gemini-2.5-flash")
    ROADMAP_DEV_STEPS: bool = Field(
        default=False,
        description="Emit granular per-operation 'step' events during roadmap generation "
        "for a detailed dev trace; production stays coarse when disabled.",
    )
    ROADMAP_AREA_CONCURRENCY: int = Field(
        default=2,
        ge=1,
        description="Max research-area model calls and evidence-review batches processed "
        "concurrently within a single stage run.",
    )

    # Real-time multiplayer collaboration (Enterprise §3.1), opt-in
    COLLABORATION_ENABLED: bool = Field(
        default=False,
        description="Enable authenticated real-time collaboration REST/WebSocket endpoints",
    )
    COLLAB_PRESENCE_TTL_SECONDS: float = Field(default=25.0, ge=0.1, le=300.0)
    COLLAB_HEARTBEAT_SECONDS: float = Field(default=10.0, ge=0.05, le=60.0)
    COLLAB_MAX_OP_BYTES: int = Field(default=65536, ge=256, le=1048576)
    COLLAB_MAX_OPS_PER_FRAME: int = Field(default=100, ge=1, le=500)
    COLLAB_MAX_CONNECTIONS_PER_ROOM: int = Field(default=50, ge=1, le=1000)
    COLLAB_RATE_LIMIT_PER_MINUTE: int = Field(default=600, ge=1, le=100000)
    COLLAB_PRESENCE_RATE_LIMIT_PER_MINUTE: int = Field(default=2400, ge=1, le=100000)
    COLLAB_OP_LOG_COMPACT_THRESHOLD: int = Field(default=500, ge=50, le=100000)
    COLLAB_OP_LOG_RETAIN: int = Field(default=200, ge=10, le=5000)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Cached settings instance provider.
    """
    settings = Settings()
    # Propagate to os.environ if present so SDKs can discover keys
    if settings.GEMINI_API_KEY and not os.getenv("GEMINI_API_KEY"):
        os.environ["GEMINI_API_KEY"] = settings.GEMINI_API_KEY
    if settings.GOOGLE_API_KEY and not os.getenv("GOOGLE_API_KEY"):
        os.environ["GOOGLE_API_KEY"] = settings.GOOGLE_API_KEY
    if settings.OPENAI_API_KEY and not os.getenv("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY
    return settings
