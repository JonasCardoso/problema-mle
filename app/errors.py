"""Error classification and resilience decisions for backend calls."""

from dataclasses import dataclass
from typing import Any

from app.contracts import BackendFailure, ErrorType


@dataclass(frozen=True)
class FailureDecision:
    """Normalized outcome used by the resilience executor."""

    error_type: ErrorType
    retry_same_backend: bool
    fallback_to_next_backend: bool


def classify_backend_error(error: BaseException) -> ErrorType:
    """Map adapter exceptions to the gateway's low-cardinality error types."""
    if isinstance(error, BackendFailure):
        return error.error_type
    if isinstance(error, TimeoutError):
        return ErrorType.TIMEOUT

    status_code = _status_code(error)
    if status_code == 429:
        return ErrorType.RATE_LIMIT
    if status_code is not None and 500 <= status_code <= 599:
        return ErrorType.SERVER_ERROR
    if status_code is not None and 400 <= status_code <= 499:
        return ErrorType.CLIENT_ERROR
    return ErrorType.OTHER


def decide_failure(error: BaseException) -> FailureDecision:
    """Return the retry/fallback action for one backend failure."""
    error_type = classify_backend_error(error)
    if error_type in (ErrorType.TIMEOUT, ErrorType.SERVER_ERROR):
        return FailureDecision(error_type, retry_same_backend=True, fallback_to_next_backend=True)
    if error_type is ErrorType.RATE_LIMIT:
        return FailureDecision(error_type, retry_same_backend=False, fallback_to_next_backend=True)
    if error_type is ErrorType.CLIENT_ERROR:
        return FailureDecision(error_type, retry_same_backend=False, fallback_to_next_backend=False)
    return FailureDecision(error_type, retry_same_backend=False, fallback_to_next_backend=True)


def _status_code(error: BaseException) -> int | None:
    """Read a provider status code without coupling adapters to one SDK."""
    status_code: Any = getattr(error, "status_code", None)
    if status_code is None:
        response = getattr(error, "response", None)
        status_code = getattr(response, "status_code", None)
    return status_code if isinstance(status_code, int) else None

