"""Central configuration, read from environment variables (see .env.example)."""
import os
from dataclasses import dataclass, field


def _f(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _f("DATABASE_URL", "sqlite:///./vault.db"))
    # Model router: primary and fallback provider names: gemini | groq | ollama | mock
    llm_primary: str = field(default_factory=lambda: _f("LLM_PRIMARY", "gemini"))
    llm_fallback: str = field(default_factory=lambda: _f("LLM_FALLBACK", "groq"))
    gemini_api_key: str = field(default_factory=lambda: _f("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: _f("GEMINI_MODEL", "gemini-2.0-flash"))
    groq_api_key: str = field(default_factory=lambda: _f("GROQ_API_KEY", ""))
    groq_model: str = field(default_factory=lambda: _f("GROQ_MODEL", "llama-3.3-70b-versatile"))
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
    # Key used to encrypt stored tokens (Fernet-style key, never committed)
    secret_key: str = field(default_factory=lambda: _f("SECRET_KEY", "dev-only-change-me"))
    # Cost model (USD per 1M tokens) used only for the usage log estimate
    price_in: float = field(default_factory=lambda: float(_f("PRICE_IN_PER_M", "0.10")))
    price_out: float = field(default_factory=lambda: float(_f("PRICE_OUT_PER_M", "0.40")))


settings = Settings()
