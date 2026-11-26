"""Routing policies for the model gateway."""

from collections.abc import Mapping, Sequence

from app.backends import LLMBackend
from app.contracts import GenerationRequest


class RoutingError(ValueError):
    """Raised when the routing configuration cannot serve a request."""


class PriorityRouter:
    """Return backends in the configured priority order.

    The router only selects an order. Timeouts, retries and fallback execution
    belong to the resilience layer.
    """

    def __init__(self, backend_order: Sequence[str], backends: Mapping[str, LLMBackend]) -> None:
        self._backend_order = tuple(backend_order)
        self._backends = backends
        self._validate_configuration()

    def _validate_configuration(self) -> None:
        if not self._backend_order:
            raise RoutingError("at least one backend is required")

        if len(set(self._backend_order)) != len(self._backend_order):
            raise RoutingError("backend order contains duplicates")

        missing = [name for name in self._backend_order if name not in self._backends]
        if missing:
            names = ", ".join(missing)
            raise RoutingError(f"configured backend is not registered: {names}")

    def route(self, request: GenerationRequest) -> list[LLMBackend]:
        """Return the configured priority chain for the request."""
        if request.model != "default":
            raise RoutingError(f"unsupported model alias: {request.model}")
        return [self._backends[name] for name in self._backend_order]

    @property
    def backend_order(self) -> tuple[str, ...]:
        """Expose the effective order for diagnostics without mutable state."""
        return self._backend_order

