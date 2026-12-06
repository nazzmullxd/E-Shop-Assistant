"""Health endpoint response schemas."""

from typing import Literal

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str


class ReadinessChecks(BaseModel):
    database: Literal["ok"]


class ReadinessResponse(BaseModel):
    status: Literal["ok"]
    checks: ReadinessChecks
