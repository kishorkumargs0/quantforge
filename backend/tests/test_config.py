from quantforge.config import Settings


def test_reads_keys_from_environment(monkeypatch):
    monkeypatch.setenv("APCA_API_KEY_ID", "test-id")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "test-secret")
    settings = Settings(_env_file=None)
    assert settings.apca_api_key_id == "test-id"
    assert settings.apca_api_secret_key.get_secret_value() == "test-secret"
    assert "test-secret" not in repr(settings)


def test_stream_url_defaults_to_iex(monkeypatch):
    monkeypatch.setenv("APCA_API_KEY_ID", "x")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "y")
    settings = Settings(_env_file=None)
    assert settings.stream_url() == "wss://stream.data.alpaca.markets/v2/iex"
    assert settings.stream_url("test") == "wss://stream.data.alpaca.markets/v2/test"
