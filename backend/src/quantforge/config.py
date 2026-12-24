from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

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
    account_refresh_seconds: float = 15.0
    risk_max_order_value: Decimal = Decimal("5000")
    risk_max_position_pct: Decimal = Decimal("0.10")
    risk_max_exposure_pct: Decimal = Decimal("0.50")
    risk_daily_loss_pct: Decimal = Decimal("0.02")
    risk_max_positions: int = 5
    robot_strategy: str = "sma_cross"
    order_sync_seconds: float = 5.0
    alpaca_apply_safe_config: bool = True
    allow_live_trading: bool = False

    state_dir: Path = REPO_ROOT / ".quantforge"

    @property
    def trading_mode(self) -> str:
        url = urlsplit(self.apca_api_base_url)
        modes = {"paper-api.alpaca.markets": "paper", "api.alpaca.markets": "live"}
        if url.scheme != "https" or url.hostname not in modes or url.path.strip("/"):
            raise ValueError(f"APCA_API_BASE_URL must be https://paper-api.alpaca.markets or https://api.alpaca.markets, not {self.apca_api_base_url}")
        return modes[url.hostname]

    def stream_url(self, feed: str | None = None) -> str:
        return f"{STREAM_HOST}/{feed or self.apca_data_feed}"
