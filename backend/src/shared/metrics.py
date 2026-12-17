"""CloudWatch Embedded Metric Format (EMF) emitter without extra SDK overhead."""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

from src.shared.clock import Clock, SystemClock

MetricUnit = Literal["Count", "Milliseconds"]


def get_metrics_logger(name: str = "nightshield.metrics") -> logging.Logger:
    """Return a dedicated logger writing raw EMF JSON lines directly to stdout/stderr."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    return logger


def build_emf_payload(
    *,
    metric_name: str,
    value: float | int = 1,
    unit: MetricUnit = "Count",
    environment: str = "local",
    service_name: str = "nightshield-api",
    clock: Clock | None = None,
) -> dict[str, Any]:
    """Build a CloudWatch EMF document using safe non-PII Environment dimensions only."""
    now_ms = int((clock or SystemClock()).utc_now().timestamp() * 1000)
    return {
        "_aws": {
            "Timestamp": now_ms,
            "CloudWatchMetrics": [
                {
                    "Namespace": f"NightShield/{environment}",
                    "Dimensions": [["Environment"]],
                    "Metrics": [{"Name": metric_name, "Unit": unit}],
                }
            ],
        },
        "Environment": environment,
        "Service": service_name,
        metric_name: value,
    }


def emit_metric(
    metric_name: str,
    *,
    value: float | int = 1,
    unit: MetricUnit = "Count",
    environment: str = "local",
    service_name: str = "nightshield-api",
    clock: Clock | None = None,
    metrics_logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Emit a single CloudWatch EMF metric log line and return the emitted dict."""
    payload = build_emf_payload(
        metric_name=metric_name,
        value=value,
        unit=unit,
        environment=environment,
        service_name=service_name,
        clock=clock,
    )
    target = metrics_logger or get_metrics_logger()
    target.info(json.dumps(payload, separators=(",", ":")))
    return payload
