"""Process liveness and dependency readiness endpoints."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.health import LivenessResponse, ReadinessResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health")


@router.get("/live", response_model=LivenessResponse, summary="Check API process liveness")
def liveness(request: Request) -> LivenessResponse:
    """Confirm the API process is running; this endpoint does not query PostgreSQL."""
    return LivenessResponse(status="ok", service=request.app.state.settings.app_name)


@router.get("/ready", response_model=ReadinessResponse, summary="Check API dependency readiness")
def readiness(db: Session = Depends(get_db)) -> ReadinessResponse:
    """Confirm the API can execute a lightweight query against PostgreSQL."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("Database readiness check failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Database is unavailable.") from exc

    return ReadinessResponse(status="ok", checks={"database": "ok"})
