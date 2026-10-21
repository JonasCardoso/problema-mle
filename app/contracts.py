"""Contracts shared by the HTTP layer and gateway components."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class GenerationRequest(BaseModel):
    """Input accepted by the generation endpoint."""

    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=10_000)
    model: str = Field(default="default", min_length=1, max_length=100)


class GenerationMetadata(BaseModel):
    backend: str
    latency_ms: float = Field(ge=0)
    attempts: int = Field(ge=1)
    fallback: bool
    request_id: str


class GenerationResponse(BaseModel):
    text: str
    metadata: GenerationMetadata


class ErrorCode(StrEnum):
    INVALID_REQUEST = "invalid_request"
    ALL_BACKENDS_UNAVAILABLE = "all_backends_unavailable"
    GATEWAY_TIMEOUT = "gateway_timeout"
    INTERNAL_ERROR = "internal_error"


class GatewayErrorBody(BaseModel):
    code: ErrorCode
    message: str
    request_id: str


class GatewayErrorResponse(BaseModel):
    error: GatewayErrorBody


class ErrorType(StrEnum):
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    SERVER_ERROR = "server_error"
    CLIENT_ERROR = "client_error"
    OTHER = "other"


class BackendResult(BaseModel):
    """Normalized result returned by any backend adapter."""

    backend: str
    text: str
    latency_ms: float = Field(ge=0)


class BackendFailure(Exception):
    """Failure raised by an adapter, classified for retry/fallback."""

    def __init__(self, error_type: ErrorType, message: str = "") -> None:
        self.error_type = error_type
        self.message = message or error_type.value
        super().__init__(self.message)


def error_payload(code: ErrorCode, message: str, request_id: str) -> dict[str, Any]:
    """Build the stable wire representation for gateway errors."""
    return GatewayErrorResponse(
        error=GatewayErrorBody(code=code, message=message, request_id=request_id)
    ).model_dump(mode="json")

