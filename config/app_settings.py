from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Anthropic
    anthropic_api_key: str

    # Supabase
    supabase_url: str = ""
    supabase_key: str = ""

    # Dashboard
    dashboard_host: str = "0.0.0.0"
    dashboard_port: int = 8000
    secret_key: str = "change-me"

    # Trading
    max_position_size: float = 1000.0
    risk_per_trade: float = 0.02
    cycle_interval_minutes: int = 5

    # Data source API keys — read from .env, never sent to the browser
    fred_api_key: str = ""
    alpha_vantage_key: str = ""
    polygon_key: str = ""
    fmp_api_key: str = ""


settings = Settings()
