"""HTTP contract and resilience tests for the gateway."""

import httpx
import pytest

from app.config import Settings
from app.main import create_app


def settings_for(provider_a_failure: str, provider_b_failure: str = "none") -> Settings:
    return Settings(
        _env_file=None,
        backends=["provider_a", "provider_b"],
        request_timeout_seconds=1,
        request_deadline_seconds=3,
        max_attempts=3,
        provider_a_latency_ms=0,
        provider_a_failure_mode=provider_a_failure,
        provider_b_latency_ms=0,
        provider_b_failure_mode=provider_b_failure,
    )


@pytest.mark.asyncio
async def test_generate_uses_primary_backend() -> None:
    app = create_app(settings_for("none"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/v1/generate", json={"prompt": "hello"})

    assert response.status_code == 200
    body = response.json()
    assert body["metadata"]["backend"] == "provider_a"
    assert body["metadata"]["attempts"] == 1
    assert body["metadata"]["fallback"] is False


@pytest.mark.asyncio
async def test_generate_falls_back_after_rate_limit() -> None:
    app = create_app(settings_for("429"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/v1/generate", json={"prompt": "hello"})

    assert response.status_code == 200
    body = response.json()
    assert body["metadata"]["backend"] == "provider_b"
    assert body["metadata"]["attempts"] == 2
    assert body["metadata"]["fallback"] is True


@pytest.mark.asyncio
async def test_generate_retries_timeout_then_falls_back() -> None:
    settings = Settings(
        _env_file=None,
        backends=["provider_a", "provider_b"],
        request_timeout_seconds=0.01,
        request_deadline_seconds=0.2,
        max_attempts=3,
        provider_a_latency_ms=50,
        provider_a_failure_mode="none",
        provider_b_latency_ms=0,
        provider_b_failure_mode="none",
    )
    app = create_app(settings)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/v1/generate", json={"prompt": "hello"})

    assert response.status_code == 200
    body = response.json()
    assert body["metadata"]["backend"] == "provider_b"
    assert body["metadata"]["attempts"] == 3
    assert body["metadata"]["fallback"] is True


@pytest.mark.asyncio
async def test_generate_returns_503_when_all_backends_fail() -> None:
    app = create_app(settings_for("5xx", "5xx"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/v1/generate", json={"prompt": "hello"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "all_backends_unavailable"


@pytest.mark.asyncio
async def test_generate_rejects_empty_prompt() -> None:
    app = create_app(settings_for("none"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/v1/generate", json={"prompt": ""})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


@pytest.mark.asyncio
async def test_generate_rejects_unknown_model_alias() -> None:
    app = create_app(settings_for("none"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/v1/generate",
            json={"prompt": "hello", "model": "unknown"},
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


@pytest.mark.asyncio
async def test_metrics_expose_success_and_backend_latency() -> None:
    app = create_app(settings_for("none"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post("/v1/generate", json={"prompt": "hello"})
        response = await client.get("/metrics")

    assert response.status_code == 200
    assert "gateway_backend_latency_seconds" in response.text
    assert 'gateway_requests_total{outcome="success"} 1.0' in response.text

