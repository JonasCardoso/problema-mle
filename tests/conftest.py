"""Test-only environment required to import the FastAPI application."""

import os


def pytest_configure() -> None:
    values = {
        "BACKENDS": "provider_a,provider_b",
        "REQUEST_TIMEOUT_SECONDS": "1",
        "REQUEST_DEADLINE_SECONDS": "3",
        "MAX_ATTEMPTS": "3",
        "PROVIDER_A_LATENCY_MS": "0",
        "PROVIDER_A_FAILURE_MODE": "none",
        "PROVIDER_B_LATENCY_MS": "0",
        "PROVIDER_B_FAILURE_MODE": "none",
    }
    for name, value in values.items():
        os.environ.setdefault(name, value)

