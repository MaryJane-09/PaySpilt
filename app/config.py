from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    jwt_secret: str
    brevo_api_key: str
    brevo_sender_email: str | None = None
    brevo_sender_name: str = "PaySplit"
    app_base_url: str = "http://localhost:8000"
    bytid_api_key: str | None = None
    bytid_webhook_secret: str | None = None
    monnify_api_key: str
    monnify_secret_key: str
    monnify_base_url: str = "https://sandbox.monnify.com"
    monnify_contract_code: str
    monnify_wallet_account: str

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_postgres_url(cls, value: str) -> str:
        # Render and several hosted Postgres providers supply postgres:// URLs;
        # this project uses psycopg 3, so select that SQLAlchemy driver.
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()
