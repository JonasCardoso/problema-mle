"""Prometheus metrics for one gateway application instance."""

from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest


class GatewayMetrics:
    """Collect backend and request metrics without prompt-level labels."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.backend_latency = Histogram(
            "gateway_backend_latency_seconds",
            "Latency of each backend attempt.",
            labelnames=("backend",),
            registry=self.registry,
        )
        self.backend_failures = Counter(
            "gateway_backend_failures",
            "Backend failures by type.",
            labelnames=("backend", "error_type"),
            registry=self.registry,
        )
        self.requests = Counter(
            "gateway_requests",
            "Gateway requests by outcome.",
            labelnames=("outcome",),
            registry=self.registry,
        )
        self.fallbacks = Counter(
            "gateway_fallbacks",
            "Backend fallback transitions.",
            labelnames=("from_backend", "to_backend"),
            registry=self.registry,
        )

    def observe_attempt(self, backend: str, latency_seconds: float, error_type: str | None) -> None:
        self.backend_latency.labels(backend=backend).observe(latency_seconds)
        if error_type is not None:
            self.backend_failures.labels(backend=backend, error_type=error_type).inc()

    def observe_request(self, outcome: str) -> None:
        self.requests.labels(outcome=outcome).inc()

    def observe_fallback(self, from_backend: str, to_backend: str) -> None:
        self.fallbacks.labels(from_backend=from_backend, to_backend=to_backend).inc()

    def render(self) -> bytes:
        return generate_latest(self.registry)

