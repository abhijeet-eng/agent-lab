from __future__ import annotations

from datetime import timedelta

from temporalio.client import Client, Schedule, ScheduleActionStartWorkflow, ScheduleIntervalSpec, ScheduleSpec

from app.agents.schemas import ExecutionRequest
from app.config import Settings
from app.workflows.workflows import YieldInvestigationWorkflow


async def create_interval_schedule(
    settings: Settings,
    schedule_id: str,
    every_minutes: int,
    execution: ExecutionRequest,
) -> str:
    client = await Client.connect(settings.temporal_address, namespace=settings.temporal_namespace)
    await client.create_schedule(
        schedule_id,
        Schedule(
            action=ScheduleActionStartWorkflow(
                YieldInvestigationWorkflow.run,
                execution,
                id=f"{schedule_id}-workflow",
                task_queue=settings.temporal_task_queue,
            ),
            spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(minutes=every_minutes))]),
        ),
    )
    return schedule_id
