from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

STREAM_HOST = "wss://stream.data.alpaca.markets/v2"
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    apca_api_key_id: str
    apca_api_secret_key: SecretStr
    apca_data_feed: str = "iex"
    apca_api_base_url: str = "https://paper-api.alpaca.markets"
    stale_after_seconds: float = 15.0
    watchlist: list[str] = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD"]
    snapshot_refresh_seconds: float = 30.0
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: list[str] = ["http://localhost:5173"]

    def stream_url(self, feed: str | None = None) -> str:
        return f"{STREAM_HOST}/{feed or self.apca_data_feed}"
