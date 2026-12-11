"""Background analytics worker (Phase 10) — default-off, same pattern as
the Phase 9 publishing worker.

Enabled with ``ANALYTICS_WORKER_ENABLED=true`` (or ``settings.
analytics_worker_enabled``). One iteration:
1. for each connected platform → collection sync (idempotent);
2. recompute platform/channel baselines;
3. evaluate alert thresholds (cooldown + dedupe inside);
4. at ``analytics_daily_digest_hour`` (UTC) build the digest snapshot.

Run standalone: ``python -m app.services.analytics.worker``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings, get_settings
from app.core.database import AsyncSessionLocal
from sqlalchemy import select

logger = logging.getLogger("neuro.analytics.worker")


async def run_once(settings: Settings | None = None) -> dict[str, object]:
    """One full iteration; returns a summary dict (also used by tests)."""
    settings = settings or get_settings()
    from app.models.publishing import PublishingAccount
    from app.services.analytics.alerts.service import (
        build_digest,
        evaluate_alerts,
    )
    from app.services.analytics.baselines.compute import compute_baselines
    from app.services.analytics.collectors.sync import AnalyticsCollector

    summary: dict[str, Any] = {
        "platforms_synced": [],
        "runs_failed": [],
        "baselines": 0,
        "alerts_fired": 0,
        "digest": None,
    }
    async with AsyncSessionLocal() as session:
        # Discover connected platforms from Phase 9 accounts.
        accounts = (
            await session.execute(
                select(PublishingAccount.platform).distinct()
            )
        ).scalars().all()
        collector = AnalyticsCollector(session, settings)
        for platform in accounts:
            try:
                run = await collector.run_sync(
                    str(platform), trigger="worker"
                )
                if run.status == "failed":
                    summary["runs_failed"].append(run.id)
                else:
                    summary["platforms_synced"].append(
                        str(platform)
                    )
            except Exception as exc:  # noqa: BLE001 — worker must survive
                logger.warning("analytics sync failed for %s: %s", platform, exc)
        for platform in accounts:
            try:
                baselines = await compute_baselines(
                    session, platform=str(platform), settings=settings
                )
                summary["baselines"] = len(baselines)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "baseline compute failed for %s: %s", platform, exc
                )
        fired = await evaluate_alerts(session, settings=settings)
        summary["alerts_fired"] = len(fired)
        now = datetime.now(UTC)
        if now.hour == settings.analytics_daily_digest_hour:
            digest = await build_digest(session)
            summary["digest"] = digest
    return summary


class AnalyticsWorkerLoop:
    """Lifespan-compatible periodic runner (interval in seconds)."""

    def __init__(self, settings: Settings, interval_seconds: int = 900) -> None:
        self._settings = settings
        self._interval = interval_seconds
        self._task: asyncio.Task[None] | None = None
        self._stopped = asyncio.Event()

    async def start(self) -> None:
        if not self._settings.analytics_worker_enabled:
            logger.info("analytics worker disabled (default-off)")
            return
        self._stopped.clear()
        self._task = asyncio.create_task(self._loop())
        logger.info("analytics worker started (interval=%ss)", self._interval)

    async def _loop(self) -> None:
        while not self._stopped.is_set():
            try:
                await run_once(self._settings)
            except Exception as exc:  # noqa: BLE001 — keep the loop alive
                logger.warning("analytics worker iteration failed: %s", exc)
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(
                    self._stopped.wait(), timeout=self._interval
                )

    async def stop(self) -> None:
        self._stopped.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        logger.info("analytics worker stopped")


if __name__ == "__main__":  # pragma: no cover — manual entry point

    async def _main() -> None:
        cfg = get_settings()
        result = await run_once(cfg)
        print(result)

    asyncio.run(_main())
