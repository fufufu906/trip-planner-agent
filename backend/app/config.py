"""Configuration management module"""

import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path)
else:
    load_dotenv()


class Settings(BaseSettings):
    app_name: str = "Travel Assistant"
    app_version: str = "1.0.0"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://localhost:5174,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:3000"
    amap_api_key: str = ""
    unsplash_access_key: str = ""
    unsplash_secret_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    log_level: str = "INFO"

    class Config:
        env_file = ".env"
        case_sensitive = False
        extra = "ignore"

    def get_cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(',')]


settings = Settings()


def get_settings():
    return settings


def validate_config():
    errors = []
    warnings = []
    if not settings.amap_api_key:
        errors.append("AMAP_API_KEY not configured")
    llm_api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not llm_api_key:
        warnings.append("LLM_API_KEY or OPENAI_API_KEY not configured")
    if errors:
        raise ValueError("Config errors:\n" + "\n".join(f"  - {e}" for e in errors))
    if warnings:
        for w in warnings:
            print(f"[WARN] {w}")
    return True


def print_config():
    amap_status = "configured" if settings.amap_api_key else "not configured"
    llm_api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    llm_base_url = os.getenv("LLM_BASE_URL") or settings.openai_base_url
    llm_model = os.getenv("LLM_MODEL_ID") or settings.openai_model
    llm_status = "configured" if llm_api_key else "not configured"
    print(f"App: {settings.app_name} v{settings.app_version}")
    print(f"Server: {settings.host}:{settings.port}")
    print(f"Amap API Key: {amap_status}")
    print(f"LLM API Key: {llm_status}")
    print(f"LLM Base URL: {llm_base_url}")
    print(f"LLM Model: {llm_model}")
    print(f"Log Level: {settings.log_level}")
