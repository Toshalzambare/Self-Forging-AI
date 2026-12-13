import os
from dotenv import load_dotenv

load_dotenv()

_MALFORMED_ENV_VARS: list[str] = []


def _safe_int(env_var: str, default: int) -> int:
    val = os.getenv(env_var)
    if val is None:
        return default
    try:
        return int(val)
    except (ValueError, TypeError):
        _MALFORMED_ENV_VARS.append(f"{env_var}={val} (expected integer, using default {default})")
        return default


def _safe_float(env_var: str, default: float) -> float:
    val = os.getenv(env_var)
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        _MALFORMED_ENV_VARS.append(f"{env_var}={val} (expected float, using default {default})")
        return default


class Config:
    """Centralized configuration loaded from environment variables."""

    # Deployment Environment
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development").lower()

    # OmniRoute / LLM
    OMNIROUTE_BASE_URL: str = os.getenv("OMNIROUTE_BASE_URL", "http://localhost:20128/v1")
    OMNIROUTE_API_KEY: str = os.getenv("OMNIROUTE_API_KEY", "")
    OMNIROUTE_MODEL: str = os.getenv("OMNIROUTE_MODEL", "auto")
    LLM_REQUEST_TIMEOUT: int = _safe_int("LLM_REQUEST_TIMEOUT", 60)
    LLM_MAX_RETRIES: int = _safe_int("LLM_MAX_RETRIES", 3)

    # Local Ollama Mode (when USE_LOCAL_OLLAMA=true, uses local Ollama instead of OmniRoute)
    USE_LOCAL_OLLAMA: bool = os.getenv("USE_LOCAL_OLLAMA", "false").strip().lower() in ("true", "1", "yes", "on")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    OLLAMA_API_KEY: str = os.getenv("OLLAMA_API_KEY", "ollama")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
    OLLAMA_TIMEOUT: int = _safe_int("OLLAMA_TIMEOUT", 120)
    OLLAMA_NUM_CTX: int = _safe_int("OLLAMA_NUM_CTX", 8192)

    # Dynamic Reply Length & Depth Configuration
    LLM_TOKENS_LOW: int = _safe_int("LLM_TOKENS_LOW", 1024)
    LLM_TOKENS_MID: int = _safe_int("LLM_TOKENS_MID", 3072)
    LLM_TOKENS_HIGH: int = _safe_int("LLM_TOKENS_HIGH", 8192)
    LLM_MIN_TOKENS_LIMIT: int = _safe_int("LLM_MIN_TOKENS_LIMIT", 256)
    LLM_MAX_TOKENS_LIMIT: int = _safe_int("LLM_MAX_TOKENS_LIMIT", 16384)
    LLM_FORGE_MAX_TOKENS: int = _safe_int("LLM_FORGE_MAX_TOKENS", 6144)
    _raw_detail: str = os.getenv("LLM_DEFAULT_DETAIL_LEVEL", "mid").strip().lower()
    LLM_DEFAULT_DETAIL_LEVEL: str = _raw_detail if _raw_detail in ("low", "mid", "high") else "mid"

    def active_llm_base_url(self) -> str:
        return self.OLLAMA_BASE_URL if self.USE_LOCAL_OLLAMA else self.OMNIROUTE_BASE_URL

    def active_llm_api_key(self) -> str:
        return (self.OLLAMA_API_KEY or "ollama") if self.USE_LOCAL_OLLAMA else self.OMNIROUTE_API_KEY

    def active_llm_model(self) -> str:
        return self.OLLAMA_MODEL if self.USE_LOCAL_OLLAMA else self.OMNIROUTE_MODEL

    def active_llm_timeout(self) -> int:
        return self.OLLAMA_TIMEOUT if self.USE_LOCAL_OLLAMA else self.LLM_REQUEST_TIMEOUT

    # Autonomous Web Research & Documentation Retrieval
    SEARCH_PROVIDER: str = os.getenv("SEARCH_PROVIDER", "duckduckgo")
    SEARCH_MAX_RESULTS: int = _safe_int("SEARCH_MAX_RESULTS", 3)
    SEARCH_TIMEOUT_SECONDS: int = _safe_int("SEARCH_TIMEOUT_SECONDS", 10)
    SEARCH_USER_AGENT: str = os.getenv(
        "SEARCH_USER_AGENT",
        "SelfForgingAI/1.0 (Autonomous Documentation Research; +https://github.com/Toshalzambare/Self-Forging-AI)"
    )

    # Novel Hybrid Tool Search Algorithm Weights & Thresholds
    HYBRID_SEARCH_THRESHOLD: float = _safe_float("HYBRID_SEARCH_THRESHOLD", 0.65)
    HYBRID_WEIGHT_INTENT: float = _safe_float("HYBRID_WEIGHT_INTENT", 0.50)
    HYBRID_WEIGHT_STRUCT: float = _safe_float("HYBRID_WEIGHT_STRUCT", 0.35)
    HYBRID_WEIGHT_PERF: float = _safe_float("HYBRID_WEIGHT_PERF", 0.15)

    # Docker Sandbox
    DOCKER_SANDBOX_IMAGE: str = os.getenv("DOCKER_SANDBOX_IMAGE", "sfa-sandbox:latest")
    DOCKER_SANDBOX_TIMEOUT: int = _safe_int("DOCKER_SANDBOX_TIMEOUT", 60)
    DOCKER_SANDBOX_MEMORY_LIMIT: str = os.getenv("DOCKER_SANDBOX_MEMORY_LIMIT", "512m")
    DOCKER_SANDBOX_NETWORK: str = os.getenv("DOCKER_SANDBOX_NETWORK", "none")

    # PostgreSQL 16
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "sfa_db")
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "sfa_user")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "changeme")
    POSTGRES_HOST: str = os.getenv("POSTGRES_HOST", "localhost")
    POSTGRES_PORT: int = _safe_int("POSTGRES_PORT", 5432)
    POSTGRES_URL: str = os.getenv(
        "POSTGRES_URL",
        "postgresql+asyncpg://sfa_user:changeme@localhost:5432/sfa_db"
    )

    # MinIO S3 Object Storage
    MINIO_ENDPOINT: str = os.getenv("MINIO_ENDPOINT", "localhost:9000")
    MINIO_ACCESS_KEY: str = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    MINIO_SECRET_KEY: str = os.getenv("MINIO_SECRET_KEY", "minioadmin123")
    MINIO_BUCKET_TOOLS: str = os.getenv("MINIO_BUCKET_TOOLS", "tool-archives")
    MINIO_BUCKET_DOCS: str = os.getenv("MINIO_BUCKET_DOCS", "user-documents")
    MINIO_USE_SSL: bool = os.getenv("MINIO_USE_SSL", "false").lower() == "true"
    TEMP_DOWNLOAD_PREFIX: str = os.getenv("TEMP_DOWNLOAD_PREFIX", "temp_down/")
    TEMP_DOWNLOAD_TTL_HOURS: int = _safe_int("TEMP_DOWNLOAD_TTL_HOURS", 24)
    TEMP_DOWNLOAD_CLEANUP_INTERVAL_HOURS: int = _safe_int("TEMP_DOWNLOAD_CLEANUP_INTERVAL_HOURS", 3)

    # SQLite Local Registry Fallback (Development)
    REGISTRY_DB_PATH: str = os.getenv("REGISTRY_DB_PATH", "./data/registry.db")

    # FastAPI Backend
    APP_NAME: str = os.getenv("APP_NAME", "Self-Forging AI Agent")
    APP_VERSION: str = os.getenv("APP_VERSION", "0.1.0")
    BACKEND_HOST: str = os.getenv("BACKEND_HOST", "0.0.0.0")
    BACKEND_PORT: int = _safe_int("BACKEND_PORT", 8000)
    
    # Parse comma-separated CORS origins
    _cors_str = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    CORS_ORIGINS: list[str] = [x.strip() for x in _cors_str.split(",") if x.strip()]

    # Forge settings
    MAX_REPAIR_RETRIES: int = _safe_int("MAX_REPAIR_RETRIES", 3)
    MAX_ADVERSARIAL_TESTS: int = _safe_int("MAX_ADVERSARIAL_TESTS", 5)

    # JWT & Session Security
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "sfa_jwt_dev_secret_change_in_production_key_128bit")
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = _safe_int("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", 15)
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = _safe_int("JWT_REFRESH_TOKEN_EXPIRE_DAYS", 7)

    # Google OAuth 2.0
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    ALLOW_MOCK_GOOGLE_AUTH: bool = os.getenv("ALLOW_MOCK_GOOGLE_AUTH", "false").lower() == "true"
    _mock_domains_str: str = os.getenv("MOCK_GOOGLE_DOMAINS", "@example.test,@example.com,@test.local")
    MOCK_GOOGLE_DOMAINS: tuple[str, ...] = tuple(x.strip() for x in _mock_domains_str.split(",") if x.strip())

    # Trusted Proxies for client IP extraction
    _trusted_proxies_str: str = os.getenv("TRUSTED_PROXIES", "127.0.0.1,::1,localhost")
    TRUSTED_PROXIES: set[str] = {x.strip() for x in _trusted_proxies_str.split(",") if x.strip()}

    @classmethod
    def validate(cls) -> list[str]:
        """Check for missing critical configuration. Returns list of non-fatal warnings."""
        warnings = []
        for malformed in _MALFORMED_ENV_VARS:
            warnings.append(f"Malformed environment variable: {malformed}")

        if cls.USE_LOCAL_OLLAMA:
            if not cls.OLLAMA_BASE_URL:
                warnings.append("OLLAMA_BASE_URL is not set while USE_LOCAL_OLLAMA=true.")
        else:
            if not cls.OMNIROUTE_API_KEY:
                warnings.append("OMNIROUTE_API_KEY is not set. LLM calls will fail.")
            if not cls.OMNIROUTE_BASE_URL:
                warnings.append("OMNIROUTE_BASE_URL is not set.")
        if not cls.POSTGRES_URL or "changeme" in cls.POSTGRES_URL:
            warnings.append("POSTGRES_URL uses default credentials - update before production use.")
        if cls.JWT_SECRET_KEY in (
            "sfa_jwt_dev_secret_change_in_production_key_128bit",
            "generate_a_random_32_char_secret_key_here",
        ) or len(cls.JWT_SECRET_KEY) < 32:
            warnings.append("JWT_SECRET_KEY uses a default or weak value - tokens can be forged.")
        if cls.ENVIRONMENT == "production":
            if not os.getenv("JWT_SECRET_KEY") or len(cls.JWT_SECRET_KEY) < 32:
                warnings.append("CRITICAL: Production deployment requires a secure, non-default JWT_SECRET_KEY.")
        if cls.ALLOW_MOCK_GOOGLE_AUTH:
            warnings.append("ALLOW_MOCK_GOOGLE_AUTH is enabled. Never enable it in production.")
        return warnings


config = Config()
