"""Central configuration, read from environment variables (see .env.example)."""
import os
from dataclasses import dataclass, field


def _load_dotenv(path: str = ".env") -> None:
    """Read KEY=VALUE lines from .env into the environment (values already set win). No extra package needed,
    and it works the same on Windows, macOS and Linux, so there is no shell command to run first."""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.split(" #")[0].strip().strip('"').strip("'")
            os.environ.setdefault(k, v)


_load_dotenv(os.environ.get("ENV_FILE", ".env"))


def _f(name: str, default: str) -> str:
    return os.environ.get(name, default).strip().strip('"').strip("'")


def _b(name: str, default: str) -> bool:
    return _f(name, default).lower() in {"1", "true", "yes", "on"}


def _db_url() -> str:
    url = _f("DATABASE_URL", "sqlite:///./vault.db")
    # Supabase/Heroku style URLs say postgres:// or postgresql://; SQLAlchemy needs the driver named.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


@dataclass
class Settings:
    database_url: str = field(default_factory=_db_url)
    # Model router: primary and fallback provider names: gemini | groq | ollama | mock
    llm_primary: str = field(default_factory=lambda: _f("LLM_PRIMARY", "groq"))
    llm_fallback: str = field(default_factory=lambda: _f("LLM_FALLBACK", "gemini"))
    gemini_api_key: str = field(default_factory=lambda: _f("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: _f("GEMINI_MODEL", "gemini-3.8-flash"))
    groq_api_key: str = field(default_factory=lambda: _f("GROQ_API_KEY", ""))
    groq_model: str = field(default_factory=lambda: _f("GROQ_MODEL", "openai/gpt-oss-120b"))
    ollama_url: str = field(default_factory=lambda: _f("OLLAMA_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: _f("OLLAMA_MODEL", "qwen2.5:7b"))
    # Embeddings: bge | hashing
    embedder: str = field(default_factory=lambda: _f("EMBEDDER", "bge"))
    bge_model: str = field(default_factory=lambda: _f("BGE_MODEL", "BAAI/bge-small-en-v1.5"))
    # Dedup thresholds
    dup_high: float = field(default_factory=lambda: float(_f("DUP_HIGH", "0.88")))
    dup_low: float = field(default_factory=lambda: float(_f("DUP_LOW", "0.70")))
    # GitHub (fine-grained token limited to the profile repository, contents: write)
    github_token: str = field(default_factory=lambda: _f("GITHUB_TOKEN", ""))
    github_api: str = field(default_factory=lambda: _f("GITHUB_API", "https://api.github.com"))
    # Key used to encrypt stored tokens and sign login tokens (never committed)
    secret_key: str = field(default_factory=lambda: _f("SECRET_KEY", "dev-only-change-me"))
    # Cost model (USD per 1M tokens) used only for the usage log estimate
    price_in: float = field(default_factory=lambda: float(_f("PRICE_IN_PER_M", "0.10")))
    price_out: float = field(default_factory=lambda: float(_f("PRICE_OUT_PER_M", "0.40")))

    # --- Authentication ---
    jwt_ttl_minutes: int = field(default_factory=lambda: int(_f("JWT_TTL_MINUTES", "720")))
    # Only for tests and local scripts: lets X-User-Id stand in for a login. Never enable in a deployment.
    allow_header_auth: bool = field(default_factory=lambda: _b("ALLOW_HEADER_AUTH", "0"))
    cors_origins: list = field(default_factory=lambda: [o.strip() for o in _f(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080").split(",") if o.strip()])

    # --- API budget protection (see app/llm/README section in the main README) ---
    cache_enabled: bool = field(default_factory=lambda: _b("LLM_CACHE", "1"))
    cache_ttl_hours: int = field(default_factory=lambda: int(_f("LLM_CACHE_TTL_HOURS", "720")))
    # Client-side requests per minute per provider, kept under the provider's free-tier limit
    rpm_gemini: int = field(default_factory=lambda: int(_f("RPM_GEMINI", "10")))
    rpm_groq: int = field(default_factory=lambda: int(_f("RPM_GROQ", "25")))
    rpm_ollama: int = field(default_factory=lambda: int(_f("RPM_OLLAMA", "600")))
    # Seconds a provider is skipped after a rate-limit or auth failure (circuit breaker)
    cooldown_rate_limit_s: int = field(default_factory=lambda: int(_f("COOLDOWN_RATE_LIMIT_S", "60")))
    cooldown_auth_s: int = field(default_factory=lambda: int(_f("COOLDOWN_AUTH_S", "600")))
    # Live model calls each user may make per day (cache hits do not count). 0 = unlimited.
    daily_llm_calls_per_user: int = field(default_factory=lambda: int(_f("DAILY_LLM_CALLS_PER_USER", "150")))
    # Longest prompt sent to a model, in characters; longer inputs are trimmed
    max_prompt_chars: int = field(default_factory=lambda: int(_f("MAX_PROMPT_CHARS", "24000")))
    provider_timeout_s: float = field(default_factory=lambda: float(_f("PROVIDER_TIMEOUT_S", "60")))


settings = Settings()
