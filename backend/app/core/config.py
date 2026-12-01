from __future__ import annotations

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEMO_MODE_DEFAULT = "true"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="RIS_", extra="ignore")

    app_name: str = "RIS Nexus"
    environment: str = "local"
    demo_mode: bool = True
    no_send_mode: bool = True

    database_url: str = "postgresql://ris:ris@localhost:55432/risnexus"

    jwt_secret: str = "demo-only-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 480

    dubai_tz: str = "Asia/Dubai"
    invoice_cutoff_day: int = 3
    daily_report_time: str = "17:05"

    eligibility_weights: str = "qa_quality:35,reliability:25,punctuality:20,workload:15,flexibility:5"

    live_graph_enabled: bool = False
    live_mdm_enabled: bool = False
    live_ai_enabled: bool = False

    cors_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    overrides = {k: v for k, v in os.environ.items() if k.startswith("RIS_")}
    return Settings(**overrides)


settings = get_settings()
