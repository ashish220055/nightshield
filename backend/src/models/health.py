"""Typed request/response models for health check endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DependencyCheck(BaseModel):
    """Health status of a single backend dependency or adapter."""

    name: str
    status: Literal["ok", "degraded"]
    detail: str


class LiveHealthResponse(BaseModel):
    """Response payload for GET /api/v1/health/live."""

    status: Literal["ok"] = "ok"
    service: str
    environment: str
    timestamp: str


class ReadyHealthResponse(BaseModel):
    """Response payload for GET /api/v1/health/ready."""

    status: Literal["ok", "degraded"]
    service: str
    environment: str
    timestamp: str
    checks: list[DependencyCheck] = Field(default_factory=list)
