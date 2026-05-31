"""Observability: structured logging, Sentry integration, and Prometheus metrics."""

from __future__ import annotations

import logging
import os
import uuid
from typing import Callable

import structlog


def configure_logging() -> None:
    """Configure structlog with JSON renderer in prod, ConsoleRenderer otherwise.

    Existing ``logging.getLogger()`` calls are preserved — structlog wraps the
    stdlib handler so all log records funnel through the same pipeline.
    """
    is_prod = os.environ.get("HAGSTRUST_ENV", "").lower() == "prod"

    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    renderer = (
        structlog.processors.JSONRenderer()
        if is_prod
        else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=shared_processors + [renderer],
        wrapper_class=structlog.make_filtering_bound_logger(logging.DEBUG),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # Bridge stdlib logging through structlog so existing getLogger() calls work.
    handler = logging.StreamHandler()
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processor=renderer,
            foreign_pre_chain=shared_processors,
        )
    )
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.DEBUG)


def init_sentry() -> None:
    """Initialise Sentry if SENTRY_DSN is set; silently skip otherwise."""
    dsn = os.environ.get("SENTRY_DSN", "")
    if not dsn:
        return

    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.starlette import StarletteIntegration

    sentry_sdk.init(
        dsn=dsn,
        integrations=[
            StarletteIntegration(transaction_style="endpoint"),
            FastApiIntegration(transaction_style="endpoint"),
        ],
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
        send_default_pii=False,
    )


# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------

from prometheus_client import Histogram  # noqa: E402

_ml_audit_histogram: Histogram | None = None


def get_ml_audit_histogram() -> Histogram:
    """Return the singleton Histogram, creating it on first call.

    Lazy construction avoids ``DuplicatedTimeseries`` errors when pytest
    reloads the module against a shared CollectorRegistry.
    """
    global _ml_audit_histogram
    if _ml_audit_histogram is None:
        _ml_audit_histogram = Histogram(
            "ml_audit_duration_seconds",
            "Duration of ML audit checks in seconds",
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
        )
    return _ml_audit_histogram


def ml_audit_duration_seconds() -> Histogram:  # noqa: D401
    """Backwards-compatible shim; prefer ``get_ml_audit_histogram()``."""
    return get_ml_audit_histogram()


def setup_metrics(app) -> None:
    """Attach prometheus-fastapi-instrumentator and expose /metrics."""
    from prometheus_fastapi_instrumentator import Instrumentator

    Instrumentator(
        should_group_status_codes=True,
        excluded_handlers=["/metrics"],
    ).instrument(app).expose(app, include_in_schema=False)


# ---------------------------------------------------------------------------
# Request-ID middleware
# ---------------------------------------------------------------------------

from starlette.middleware.base import BaseHTTPMiddleware  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import Response  # noqa: E402


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Inject a unique request_id into structlog context and response headers."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response: Response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response
