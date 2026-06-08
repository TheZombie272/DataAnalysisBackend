from __future__ import annotations

import os
from dataclasses import dataclass


def _get_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(slots=True)
class AppSettings:
    llm_provider: str = "ollama"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "phi4-mini"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "phi4-mini"
    ollama_timeout_seconds: int = 30
    ollama_allow_fallback: bool = True
    mcp_transport: str = "http"
    mcp_server_url: str | None = None
    mcp_api_key: str | None = None
    schema_cache_ttl_seconds: int = 300
    default_max_rows: int = 100
    allow_write_default: bool = False
    http_host: str = "127.0.0.1"
    http_port: int = 8000
    demo_database_id: str = "demo-db"

    @classmethod
    def from_env(cls) -> "AppSettings":
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", cls.llm_provider),
            llm_api_key=os.getenv("LLM_API_KEY"),
            llm_base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434"),
            llm_model=os.getenv("LLM_MODEL", cls.llm_model),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", cls.ollama_base_url),
            ollama_model=os.getenv("OLLAMA_MODEL", cls.ollama_model),
            ollama_timeout_seconds=_get_int("OLLAMA_TIMEOUT_SECONDS", cls.ollama_timeout_seconds),
            ollama_allow_fallback=_get_bool("OLLAMA_ALLOW_FALLBACK", cls.ollama_allow_fallback),
            mcp_transport=os.getenv("MCP_TRANSPORT", cls.mcp_transport),
            mcp_server_url=os.getenv("MCP_SERVER_URL"),
            mcp_api_key=os.getenv("MCP_API_KEY"),
            schema_cache_ttl_seconds=_get_int("SCHEMA_CACHE_TTL_SECONDS", cls.schema_cache_ttl_seconds),
            default_max_rows=_get_int("DEFAULT_MAX_ROWS", cls.default_max_rows),
            allow_write_default=_get_bool("ALLOW_WRITE_DEFAULT", cls.allow_write_default),
            http_host=os.getenv("HTTP_HOST", cls.http_host),
            http_port=_get_int("HTTP_PORT", cls.http_port),
            demo_database_id=os.getenv("DEMO_DATABASE_ID", cls.demo_database_id),
        )