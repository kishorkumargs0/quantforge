import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from quantforge.api import main
from quantforge.config import Settings
from quantforge.marketdata import ReplaySource


class QuietStream(ReplaySource):
    def __init__(self, url, key, secret, symbols):
        super().__init__([])
        self.symbols = symbols


class FakeAlpaca:
    def __init__(self):
        self.config = {"no_shorting": False, "max_margin_multiplier": "4"}
        self.seen = []
        self.closes_in = timedelta(hours=2)

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.seen.append((request.method, path))
        now = datetime.now(timezone.utc)
        if path == "/v2/account/configurations":
            if request.method == "PATCH":
                self.config.update(json.loads(request.content))
            return httpx.Response(200, json=self.config)
        if path == "/v2/account":
            return httpx.Response(200, json={"equity": "100000", "last_equity": "100000", "cash": "100000", "status": "ACTIVE"})
        if path == "/v2/clock":
            return httpx.Response(200, json={"is_open": True, "timestamp": now.isoformat(), "next_open": (now + timedelta(days=1)).isoformat(), "next_close": (now + self.closes_in).isoformat()})
        if path.endswith("/bars"):
            return httpx.Response(200, json={"bars": [], "next_page_token": None})
        if path == "/v2/stocks/snapshots":
            return httpx.Response(200, json={})
        return httpx.Response(200, json=[])


@pytest.fixture
def start(monkeypatch, tmp_path):
    def build(url, **extra):
        alpaca = FakeAlpaca()
        real_client = httpx.AsyncClient
        monkeypatch.setattr(main.httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(alpaca.handler)))
        monkeypatch.setattr(main, "AlpacaStream", QuietStream)
        settings = Settings(_env_file=None, apca_api_key_id="k", apca_api_secret_key="s", apca_api_base_url=url, state_dir=tmp_path, order_sync_seconds=0.01, **extra)
        return alpaca, main.build_app(settings, ["NVDA"], "iex")

    return build


def robot_when(client, ready):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        body = client.get("/api/robot").json()
        if ready(body):
            return body
        time.sleep(0.01)
    raise AssertionError(f"never got there: {body}")


def reasons(body):
    return [b["reason"] for b in body["blocks"]]


def test_a_paper_account_is_made_safe_and_the_robot_can_start(start):
    alpaca, app = start("https://paper-api.alpaca.markets")
    with TestClient(app) as client:
        body = robot_when(client, lambda b: b["blocks"] == [] and b["market_open"])
        assert body["available"] and not body["enabled"]
        client.post("/api/robot", json={"enabled": True})
        robot_when(client, lambda b: b["enabled"])
    assert alpaca.config == {"no_shorting": True, "max_margin_multiplier": "1"}


def test_the_robot_treats_the_last_seconds_before_the_close_as_closed(start, monkeypatch):
    built = []
    real_robot = main.Robot
    monkeypatch.setattr(main, "Robot", lambda **kwargs: built.append(real_robot(**kwargs)) or built[-1])
    alpaca, app = start("https://paper-api.alpaca.markets")
    alpaca.closes_in = timedelta(seconds=10)
    with TestClient(app) as client:
        robot_when(client, lambda b: b["market_open"] is not None)
        assert built[0].market_open() is False


def test_a_live_account_is_left_alone_and_blocked(start):
    alpaca, app = start("https://api.alpaca.markets")
    with TestClient(app) as client:
        body = robot_when(client, lambda b: "orders_not_loaded" not in reasons(b))
        assert reasons(body) == ["live_not_allowed", "unsafe_account"]
    assert all(method == "GET" for method, _ in alpaca.seen)
