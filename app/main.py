"""HTTP application for the model gateway."""

from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST

from app.backends import FakeBackendConfig, build_fake_backends
from app.config import Settings, get_settings
from app.contracts import ErrorCode, GenerationMetadata, GenerationRequest, GenerationResponse, error_payload
from app.resilience import ResilienceError, ResilienceExecutor
from app.router import PriorityRouter, RoutingError
from app.metrics import GatewayMetrics


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the FastAPI application and its gateway dependencies."""
    settings = settings or get_settings()
    backend_configs = [
        FakeBackendConfig(
            name="provider_a",
            latency_ms=settings.provider_a_latency_ms,
            failure_mode=settings.provider_a_failure_mode,
        ),
        FakeBackendConfig(
            name="provider_b",
            latency_ms=settings.provider_b_latency_ms,
            failure_mode=settings.provider_b_failure_mode,
        ),
    ]
    all_backends = build_fake_backends(backend_configs)
    registry = {name: all_backends[name] for name in settings.backends if name in all_backends}
    router = PriorityRouter(settings.backends, registry)
    metrics = GatewayMetrics()
    executor = ResilienceExecutor(
        timeout_seconds=settings.request_timeout_seconds,
        deadline_seconds=settings.request_deadline_seconds,
        max_attempts=settings.max_attempts,
        backoff_base_seconds=0.1,
        jitter_ratio=0.1,
        observe_attempt=metrics.observe_attempt,
    )

    app = FastAPI(
        title="Model Gateway",
        description="Gateway HTTP para geração de texto com múltiplos backends.",
        version="0.1.0",
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = request.headers.get("x-request-id", str(uuid4()))
        return JSONResponse(
            content=error_payload(ErrorCode.INVALID_REQUEST, "O corpo da requisição é inválido.", request_id),
            status_code=400,
        )

    @app.exception_handler(ResilienceError)
    async def resilience_exception_handler(request: Request, exc: ResilienceError) -> JSONResponse:
        metrics.observe_request("timeout" if exc.error_type.value == "timeout" else "failed")
        request_id = request.headers.get("x-request-id", str(uuid4()))
        is_timeout = exc.error_type.value == "timeout"
        code = ErrorCode.GATEWAY_TIMEOUT if is_timeout else ErrorCode.ALL_BACKENDS_UNAVAILABLE
        status = 504 if is_timeout else 503
        return JSONResponse(
            content=error_payload(code, "Nenhum backend conseguiu atender a requisição.", request_id),
            status_code=status,
        )

    @app.exception_handler(RoutingError)
    async def routing_exception_handler(request: Request, exc: RoutingError) -> JSONResponse:
        request_id = request.headers.get("x-request-id", str(uuid4()))
        return JSONResponse(
            content=error_payload(ErrorCode.INVALID_REQUEST, str(exc), request_id),
            status_code=400,
        )

    @app.post(
        "/v1/generate",
        response_model=GenerationResponse,
        summary="Generate text",
        description="Gera texto usando a cadeia de backends configurada por prioridade.",
        tags=["generation"],
    )
    async def generate(request: GenerationRequest, http_request: Request) -> GenerationResponse:
        request_id = http_request.headers.get("x-request-id", str(uuid4()))
        started = perf_counter()
        result = await executor.execute(request, router.route(request))
        metrics.observe_request("success")
        if result.fallback:
            metrics.observe_fallback(
                router.backend_order[0],
                result.result.backend,
            )
        return GenerationResponse(
            text=result.result.text,
            metadata=GenerationMetadata(
                backend=result.result.backend,
                latency_ms=(perf_counter() - started) * 1000,
                attempts=result.attempts,
                fallback=result.fallback,
                request_id=request_id,
            ),
        )

    @app.get(
        "/metrics",
        summary="Prometheus metrics",
        description="Expõe métricas de latência, falhas, requisições e fallback.",
        tags=["observability"],
    )
    async def metrics_endpoint() -> Response:
        return Response(content=metrics.render(), media_type=CONTENT_TYPE_LATEST)

    @app.get(
        "/health",
        summary="Health check",
        description="Verifica se o processo e sua configuração foram carregados.",
        tags=["health"],
    )
    async def health() -> dict[str, object]:
        return {"status": "ok", "backends": list(router.backend_order)}

    return app


app = create_app()
