from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, model_validator


class Settings(BaseSettings):
    app_name: str = "HireSense AI"
    app_env: str = "development"
    secret_key: str = "development-only-change-me"
    access_token_expire_minutes: int = Field(default=60, ge=5, le=1440)
    database_url: str = "sqlite:///./hiresense.db"
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"
    max_upload_bytes: int = Field(default=8 * 1024 * 1024, ge=1024, le=25 * 1024 * 1024)
    enable_sentence_transformers: bool = False
    sentence_transformer_model: str = "all-MiniLM-L6-v2"

    # Gmail / SMTP settings for password-reset emails
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True
    frontend_base_url: str = "http://127.0.0.1:8000"

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.app_env.lower() == "production":
            if len(self.secret_key) < 32 or self.secret_key == "development-only-change-me":
                raise ValueError("Production requires a unique SECRET_KEY of at least 32 characters.")
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are not allowed in production.")
            if self.database_url.startswith("sqlite"):
                raise ValueError("Production deployments must use PostgreSQL, not SQLite.")
            if not (self.smtp_host and self.smtp_username and self.smtp_password and self.smtp_from_email):
                raise ValueError(
                    "Production password recovery requires SMTP_HOST, SMTP_USERNAME, "
                    "SMTP_PASSWORD and SMTP_FROM_EMAIL."
                )
        return self


settings = Settings()
