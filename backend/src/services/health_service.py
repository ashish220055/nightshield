"""Health service handling process liveness and dependency readiness checks."""

from __future__ import annotations

from collections.abc import Sequence

from src.integrations.interfaces import HealthCheckable
from src.models.health import DependencyCheck, LiveHealthResponse, ReadyHealthResponse
from src.shared.clock import Clock, SystemClock
from src.shared.config import Settings
from src.shared.errors import ServiceUnavailableError


class HealthService:
    """Compute liveness and dependency readiness without leaking secrets."""

    def __init__(
        self,
        *,
        settings: Settings,
        clock: Clock | None = None,
        dependencies: Sequence[HealthCheckable] = (),
    ) -> None:
        self._settings = settings
        self._clock = clock or SystemClock()
        self._dependencies = list(dependencies)

    def check_live(self) -> LiveHealthResponse:
        """Return immediate process liveness response."""
        return LiveHealthResponse(
            status="ok",
            service=self._settings.service_name,
            environment=self._settings.app_env,
            timestamp=self._clock.utc_now_iso(),
        )

    def check_ready(self) -> ReadyHealthResponse:
        """Evaluate all configured dependency health checks."""
        checks: list[DependencyCheck] = [dep.health_check() for dep in self._dependencies]
        degraded = [check for check in checks if check.status != "ok"]
        if degraded:
            raise ServiceUnavailableError(
                "One or more backend dependencies are degraded.",
                details={
                    "status": "degraded",
                    "checks": [check.model_dump() for check in checks],
                },
            )
        return ReadyHealthResponse(
            status="ok",
            service=self._settings.service_name,
            environment=self._settings.app_env,
            timestamp=self._clock.utc_now_iso(),
            checks=checks,
        )
