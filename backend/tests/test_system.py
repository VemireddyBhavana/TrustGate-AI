from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pymongo.errors import ServerSelectionTimeoutError

from app.core.config import Settings
from app.db.mongo import Database
from app.main import create_app


def settings(**overrides) -> Settings:
    values = {"app_env": "test", "mongodb_uri": None, "cors_allowed_origins": []}
    return Settings(_env_file=None, **(values | overrides))


@pytest.fixture
def client():
    with TestClient(create_app(settings())) as test_client:
        yield test_client


def test_health_does_not_require_database(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "trustgate-ai-api"}
    assert response.headers["cache-control"] == "no-store"


def test_readiness_without_database(client):
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}


def test_readiness_with_successful_probe(client):
    client.app.state.database = Mock(is_ready=AsyncMock(return_value=True), close=AsyncMock())
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "available"}
    client.app.state.database.is_ready.assert_awaited_once()


@pytest.mark.parametrize(
    "overrides",
    [
        {"api_host": "public.example.invalid"},
        {"api_port": 70000},
        {"app_env": "production"},
        {"cors_allowed_origins": ["*"]},
        {"cors_allowed_origins": ["https://remote.example.invalid:5173"]},
        {"mongodb_uri": "mongodb://localhost:27028/?replicaSet=trustgate-dev"},
        {"mongodb_uri": "mongodb://demo:example@localhost/?tls=false"},
        {"payment_mode": "real"},
    ],
)
def test_invalid_settings_rejected(overrides):
    with pytest.raises(ValidationError):
        settings(**overrides)


def test_money_and_experimental_defaults():
    config = settings()
    assert config.payment_mode == "simulation"
    assert not config.enable_audio_analysis
    assert not config.enable_video_analysis
    assert not config.enable_deepfake_audio
    assert not config.enable_deepfake_video


def test_configured_credentials_stay_out_of_system_responses():
    config = settings(mongodb_uri="mongodb://demo:SYNTHETIC_PRIVATE_MARKER@localhost:1")
    with TestClient(create_app(config)) as test_client:
        for route, expected in [("health", 200), ("ready", 503)]:
            response = test_client.get(f"/api/v1/{route}")
            assert response.status_code == expected
            assert "SYNTHETIC_PRIVATE_MARKER" not in response.text
            assert "mongodb://" not in response.text


def test_cors_allows_only_configured_origin():
    origin = "http://localhost:5173"
    with TestClient(create_app(settings(cors_allowed_origins=[origin]))) as test_client:
        route = "/api/v1/health"
        allowed = test_client.options(
            route, headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
        )
        denied = test_client.options(
            route,
            headers={
                "Origin": "https://evil.example.invalid",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == origin
        assert "access-control-allow-credentials" not in allowed.headers
        assert denied.status_code == 400
        assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize(
    ("topology", "expected_ready"),
    [
        ({"setName": "demo", "isWritablePrimary": True}, True),
        ({"msg": "isdbgrid"}, True),
        ({"setName": "demo", "isWritablePrimary": False}, False),
        ({"isWritablePrimary": True}, False),
    ],
)
def test_probe_distinguishes_transaction_topology(topology, expected_ready):
    import asyncio

    probe = object.__new__(Database)
    hello = {"logicalSessionTimeoutMinutes": 30, "maxWireVersion": 25} | topology
    probe.client = Mock(admin=Mock(command=AsyncMock(side_effect=[{"ok": 1}, hello])))
    probe.database = Mock(command=AsyncMock())
    assert asyncio.run(probe.is_ready()) is expected_ready
    assert probe.database.command.await_count == int(expected_ready)


def test_probe_returns_false_on_database_error():
    import asyncio

    probe = object.__new__(Database)
    command = AsyncMock(side_effect=ServerSelectionTimeoutError("synthetic private detail"))
    probe.client = Mock(admin=Mock(command=command))
    assert asyncio.run(probe.is_ready()) is False
