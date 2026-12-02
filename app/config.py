from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://bot:bot@localhost:5432/botdb"
    secret_key: str = "dev-secret-change-me"
    cron_secret: str = ""
    dashboard_origins: str = "http://localhost:3000"

    gemini_api_key: str = ""
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    embed_dim: int = 768

    crawl_delay_seconds: float = 0.7
    crawl_user_agent: str = "BizBotCrawler/1.0"
    crawl_max_pdf_mb: int = 8

    chat_rate_limit_per_min: int = 12
    daily_message_cap_per_tenant: int = 150
    rag_top_k: int = 6
    rag_max_distance: float = 0.8

    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_token: str = ""
    whatsapp_graph_version: str = "v21.0"

    superadmin_email: str = "admin@example.com"
    superadmin_password: str = "change-me-now"
    reviewer_email: str = ""
    reviewer_password: str = ""

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url.strip()
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def dashboard_origin_list(self) -> list[str]:
        return [o.strip() for o in self.dashboard_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
