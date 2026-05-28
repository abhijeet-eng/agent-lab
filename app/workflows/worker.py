from __future__ import annotations

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from app.config import get_settings
from app.observability.logging import configure_logging
from app.workflows.activities import (
    detect_excursion_activity,
    correlate_signals_activity,
    get_maintenance_events_activity,
    get_lot_data_activity,
    get_tool_telemetry_activity,
    get_yield_data_activity,
    recommend_actions_activity,
    summarize_findings_activity,
)
from app.workflows.workflows import YieldInvestigationWorkflow

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    client = await Client.connect(settings.temporal_address, namespace=settings.temporal_namespace)
    worker = Worker(
        client,
        task_queue=settings.temporal_task_queue,
        workflows=[YieldInvestigationWorkflow],
        activities=[
            get_lot_data_activity,
            get_yield_data_activity,
            get_tool_telemetry_activity,
            get_maintenance_events_activity,
            detect_excursion_activity,
            correlate_signals_activity,
            recommend_actions_activity,
            summarize_findings_activity,
        ],
    )
    logger.info("temporal_worker_started", extra={"task_queue": settings.temporal_task_queue})
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
