from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi import status as http_status

from app.schemas.system import ActivityResponse, ComponentReadiness, SystemOverviewResponse
from app.services.activity import ActivityService
from app.services.health import database_is_ready, redis_is_ready

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/system", tags=["system"])


@router.get("/overview", response_model=SystemOverviewResponse)
async def overview(request: Request) -> SystemOverviewResponse:
    settings = request.app.state.settings
    database_ready, redis_ready_state = await asyncio.gather(
        database_is_ready(request.app.state.database, settings.database_connect_timeout_seconds),
        redis_is_ready(request.app.state.redis_client, settings.redis_connect_timeout_seconds),
    )
    latest_workflow = None
    if database_ready:
        try:
            latest_workflow = await ActivityService(request.app.state.database).latest_workflow()
        except Exception as exc:
            logger.warning(
                "latest_workflow_lookup_failed",
                extra={"component": "database", "exception_type": type(exc).__name__},
            )
            database_ready = False
    all_ready = database_ready and redis_ready_state
    return SystemOverviewResponse(
        platform=settings.app_name,
        version=settings.app_version,
        status="ready" if all_ready else "degraded",
        backend=ComponentReadiness(status="available"),
        database=ComponentReadiness(status="available" if database_ready else "unavailable"),
        redis=ComponentReadiness(status="available" if redis_ready_state else "unavailable"),
        uptime_seconds=max(0.0, time.monotonic() - request.app.state.started_at),
        latest_workflow=latest_workflow,
    )


@router.get("/activity", response_model=ActivityResponse)
async def activity(
    request: Request,
    limit: int = Query(default=12, ge=1, le=50),
) -> ActivityResponse:
    try:
        items = await ActivityService(request.app.state.database).recent_activity(limit)
    except Exception as exc:
        logger.warning(
            "recent_activity_lookup_failed",
            extra={"component": "database", "exception_type": type(exc).__name__},
        )
        raise HTTPException(
            status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "activity_unavailable",
                "message": (
                    "Recent activity is unavailable while database connectivity is degraded."
                ),
            },
        ) from None
    return ActivityResponse(items=items, count=len(items))
