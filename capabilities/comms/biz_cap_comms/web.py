"""Signed-in reads, mounted under /v1 (never the public /webhooks)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from biz_kernel.auth.deps import CurrentUser, DbSession
from biz_kernel.workflows.models import SopRun
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import or_, select

from biz_cap_comms.models import Outbox


class PreparedOut(BaseModel):
    """A message a role wrote for a task, sent or not."""

    id: uuid.UUID
    channel: str
    to: str
    subject: str
    body: str
    status: str  # queued means it passed the send gate and has not gone out
    reasons: list[str]  # why the gate stopped it
    created_at: datetime
    sent_at: datetime | None


def build_owner_router(rt: Any) -> APIRouter:
    router = APIRouter(prefix="/comms", tags=["comms"])

    @router.get("/tasks/{task_id}/messages", response_model=list[PreparedOut])
    def messages(task_id: uuid.UUID, _: CurrentUser, session: DbSession) -> list[PreparedOut]:
        """What the task's runs wrote, oldest first.

        In shadow mode nothing is staged for approval, so this is where the owner reads what
        would have been sent. A run's messages carry its id in their idempotency key.
        """
        runs = list(session.scalars(select(SopRun.id).where(SopRun.task_id == task_id)))
        if not runs:
            return []
        rows = session.scalars(
            select(Outbox)
            .where(
                or_(
                    *(Outbox.idempotency_key.startswith(f"{run}:", autoescape=True) for run in runs)
                )
            )
            .order_by(Outbox.created_at, Outbox.id)
        )
        return [
            PreparedOut(
                id=row.id,
                channel=row.channel,
                to=row.to,
                subject=row.subject,
                body=row.body,
                status=row.status,
                reasons=[str(r) for r in (row.gate_report or {}).get("reasons", [])],
                created_at=row.created_at,
                sent_at=row.sent_at,
            )
            for row in rows
        ]

    return router
