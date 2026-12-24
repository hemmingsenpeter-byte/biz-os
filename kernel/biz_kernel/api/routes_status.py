"""Status routes: overview, goal scorecard, health alerts and tasks.

Read-only except for two owner actions: clearing an alert and closing a task.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from biz_kernel.api.routes_approvals import identity
from biz_kernel.approvals.models import StagedOperation
from biz_kernel.audit.log import AuditEntry, record
from biz_kernel.auth.deps import CurrentUser, DbSession, OwnerUser
from biz_kernel.control import service as control
from biz_kernel.db import utcnow, uuid7_time
from biz_kernel.evidence.models import EvidenceEvent
from biz_kernel.goals.service import scorecard
from biz_kernel.health import service as health
from biz_kernel.health.models import Alert, Schedule
from biz_kernel.packets.bus import Packet
from biz_kernel.records import service as tasks_service
from biz_kernel.records.models import Task
from biz_kernel.tools.shadow import SHADOW_EVIDENCE
from biz_kernel.workflows.models import SopRun

HEARTBEAT = "heartbeat:"
WORKER_GRACE = timedelta(minutes=2)


class ScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    key: str
    target: Decimal
    actual: Decimal | None
    trend: str
    rag: str


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    subject: str
    message: str
    at: datetime
    # Additive: who cleared it, and the task a failed run belongs to.
    cleared_at: datetime | None = None
    cleared_by: str | None = None
    task_id: uuid.UUID | None = None
    task_title: str | None = None


class OverviewOut(BaseModel):
    """What the console shows on every page: is it working, and what is waiting for a person."""

    business: str | None
    paused: bool
    # ok: the worker has run on time. late: it has not. unknown: it has never run.
    worker: Literal["ok", "late", "unknown"]
    last_heartbeat: datetime | None
    approvals_waiting: int
    tasks_needing_owner: int
    open_alerts: int


class CloseIn(BaseModel):
    reason: str = Field(max_length=500)


class SourceOut(BaseModel):
    """The packet that started a task's work, as the role received it. Untrusted content."""

    packet_id: uuid.UUID
    type: str
    summary: str
    payload: dict[str, Any]
    at: datetime


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    job_id: uuid.UUID | None
    title: str
    kind: str
    goal_key: str | None
    due_at: datetime | None
    assignee: str | None
    status: str
    # Additive: where the work stands, and how its latest run ended.
    state: str | None = None
    run_status: str | None = None
    created_at: datetime | None = None
    reason: str | None = None  # why a role handed it to the owner


class VerdictOut(BaseModel):
    decision: str
    reason: str


class ShadowOut(BaseModel):
    """A suppression's policy evidence, without message bodies or recipients."""

    tool: str
    effects: list[str]
    policy: VerdictOut | None
    pre_approved: bool
    staged_op_id: str | None


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    ref: str | None
    task_id: uuid.UUID | None
    job_id: uuid.UUID | None
    at: datetime
    subject: str | None = None
    reason: str | None = None
    shadow: ShadowOut | None = None


def _uuid(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if value else None
    except ValueError:
        return None


def _shadow(entry: AuditEntry) -> ShadowOut:
    detail: dict[str, Any] = entry.detail or {}
    policy = detail.get("policy")
    verdict = (
        VerdictOut(decision=str(policy["decision"]), reason=str(policy.get("reason", "")))
        if isinstance(policy, dict) and isinstance(policy.get("decision"), str)
        else None
    )
    effects = detail.get("effects")
    staged_op_id = detail.get("staged_op_id")
    return ShadowOut(
        tool=entry.subject or "",
        effects=[str(effect) for effect in effects] if isinstance(effects, list) else [],
        policy=verdict,
        pre_approved=detail.get("pre_approved") is True,
        staged_op_id=staged_op_id if isinstance(staged_op_id, str) else None,
    )


def _tasks_out(session: Session, tasks: list[Task]) -> list[TaskOut]:
    ids = [task.id for task in tasks]
    runs = tasks_service.latest_runs(session, ids)
    reasons = tasks_service.handover_reasons(session, ids)
    listed = []
    for task in tasks:
        run = runs.get(task.id)
        out = TaskOut.model_validate(task)
        out.state = tasks_service.state_of(task, run)
        out.run_status = run.status if run is not None else None
        out.created_at = uuid7_time(task.id)
        out.reason = reasons.get(task.id)
        listed.append(out)
    return listed


def _alerts_out(session: Session, alerts: list[Alert]) -> list[AlertOut]:
    """Alerts with the task each failed run belongs to, so the owner can go straight to it."""
    failed = [a.subject for a in alerts if a.kind == tasks_service.RUN_FAILED]
    linked = (
        {
            run_id: (task_id, title)
            for run_id, task_id, title in session.execute(
                select(SopRun.id, Task.id, Task.title)
                .join(Task, Task.id == SopRun.task_id)
                .where(SopRun.id.in_(failed))
            )
        }
        if failed
        else {}
    )
    out = []
    for alert in alerts:
        item = AlertOut.model_validate(alert)
        item.task_id, item.task_title = linked.get(alert.subject, (None, None))
        out.append(item)
    return out


def _worker(session: Session, now: datetime) -> tuple[Literal["ok", "late", "unknown"], Any]:
    """The worker's sign of life: no role has woken for two of the shortest cadences."""
    last = health.newest_run(session, HEARTBEAT)
    if last is None:
        return "unknown", None
    every = session.scalar(
        select(func.min(Schedule.every_seconds)).where(Schedule.name.startswith(HEARTBEAT))
    )
    late = now - last > timedelta(seconds=2 * (every or 0)) + WORKER_GRACE
    return ("late" if late else "ok"), last


def router() -> APIRouter:
    r = APIRouter()

    @r.get("/overview", response_model=OverviewOut, tags=["health"])
    def overview(_: CurrentUser, session: DbSession, request: Request) -> OverviewOut:
        worker, last = _worker(session, utcnow())
        paused = control.is_paused(session)
        manifest = getattr(request.app.state, "manifest", None)
        return OverviewOut(
            business=getattr(manifest, "name", None),
            paused=paused,
            worker="ok" if paused and worker == "late" else worker,  # paused roles never wake
            last_heartbeat=last,
            approvals_waiting=session.scalar(
                select(func.count())
                .select_from(StagedOperation)
                .where(StagedOperation.status == "pending")
            )
            or 0,
            tasks_needing_owner=tasks_service.count_needing_owner(session),
            open_alerts=session.scalar(
                select(func.count()).select_from(Alert).where(Alert.acknowledged.is_(False))
            )
            or 0,
        )

    @r.get("/goals/scorecard", response_model=list[ScoreOut], tags=["goals"])
    def goals_scorecard(_: CurrentUser, session: DbSession) -> list:  # type: ignore[type-arg]
        return scorecard(session, utcnow())

    @r.get("/health/alerts", response_model=list[AlertOut], tags=["health"])
    def health_alerts(_: CurrentUser, session: DbSession, cleared: bool = False) -> list[AlertOut]:
        """Open alerts, oldest first; with `cleared`, the 20 most recently cleared instead."""
        rows = health.cleared_alerts(session) if cleared else health.open_alerts(session)
        return _alerts_out(session, rows)

    @r.post("/health/alerts/{alert_id}/clear", response_model=AlertOut, tags=["health"])
    def clear_alert(alert_id: uuid.UUID, owner: OwnerUser, session: DbSession) -> AlertOut:
        """The owner has seen it. The alert is kept, with who cleared it."""
        alert = session.get(Alert, alert_id, with_for_update=True)
        if alert is None:
            raise HTTPException(404, "no such alert")
        if not alert.acknowledged:
            health.clear_alert(session, alert, identity(owner), utcnow())
            record(session, identity(owner), "alert", str(alert.id), event="cleared")
        return _alerts_out(session, [alert])[0]

    @r.get("/tasks", response_model=list[TaskOut], tags=["tasks"])
    def tasks(
        _: CurrentUser,
        session: DbSession,
        status: str | None = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 500,
    ) -> list[TaskOut]:
        """Open tasks first, then by due date, then newest."""
        q = (
            select(Task)
            .order_by((Task.status != "open"), Task.due_at.nulls_last(), Task.id.desc())
            .limit(limit)
        )
        if status:
            q = q.where(Task.status == status)
        return _tasks_out(session, list(session.scalars(q)))

    @r.get("/tasks/{task_id}", response_model=TaskOut, tags=["tasks"])
    def task(task_id: uuid.UUID, _: CurrentUser, session: DbSession) -> TaskOut:
        row = session.get(Task, task_id)
        if row is None:
            raise HTTPException(404, "no such task")
        return _tasks_out(session, [row])[0]

    @r.post("/tasks/{task_id}/close", response_model=TaskOut, tags=["tasks"])
    def close(task_id: uuid.UUID, body: CloseIn, owner: OwnerUser, session: DbSession) -> TaskOut:
        """Close a task no role will finish. It is recorded as closed, never as done."""
        try:
            row = tasks_service.close_task(session, task_id, identity(owner), body.reason)
        except LookupError as exc:
            raise HTTPException(404, "no such task") from exc
        except tasks_service.CannotClose as exc:
            raise HTTPException(409, str(exc)) from exc
        return _tasks_out(session, [row])[0]

    @r.get("/tasks/{task_id}/source", response_model=SourceOut | None, tags=["tasks"])
    def source(task_id: uuid.UUID, _: CurrentUser, session: DbSession) -> SourceOut | None:
        """What started this task: the message, call or note a role was woken by."""
        row = session.get(Task, task_id)
        if row is None:
            raise HTTPException(404, "no such task")
        packet = session.get(Packet, row.source_packet_id) if row.source_packet_id else None
        if packet is None:
            return None
        return SourceOut(
            packet_id=packet.id,
            type=packet.type,
            summary=packet.summary,
            payload=packet.payload,
            at=packet.created_at,
        )

    @r.get("/tasks/{task_id}/activity", response_model=list[ActivityOut], tags=["tasks"])
    def task_activity(task_id: uuid.UUID, _: CurrentUser, session: DbSession) -> list[ActivityOut]:
        """Evidence that can support this task, including unassigned evidence on its job."""
        row = session.get(Task, task_id)
        if row is None:
            raise HTTPException(404, "no such task")
        scope = EvidenceEvent.task_id == task_id
        if row.job_id is not None:
            scope = or_(
                scope,
                EvidenceEvent.task_id.is_(None) & (EvidenceEvent.job_id == row.job_id),
            )
        events = list(
            session.scalars(
                select(EvidenceEvent).where(scope).order_by(EvidenceEvent.at, EvidenceEvent.id)
            )
        )
        identifiers = {
            packet_id
            for event in events
            if (
                event.kind == "packet:escalation.raised"
                and (packet_id := _uuid(event.ref)) is not None
            )
        }
        escalations = (
            {
                str(packet.id): packet
                for packet in session.scalars(
                    select(Packet).where(
                        Packet.id.in_(identifiers), Packet.type == "escalation.raised"
                    )
                )
            }
            if identifiers
            else {}
        )
        audit_ids = {
            audit_id
            for event in events
            if event.kind == SHADOW_EVIDENCE and (audit_id := _uuid(event.ref)) is not None
        }
        suppressions = (
            {
                str(entry.id): _shadow(entry)
                for entry in session.scalars(
                    select(AuditEntry).where(
                        AuditEntry.id.in_(audit_ids), AuditEntry.kind == SHADOW_EVIDENCE
                    )
                )
            }
            if audit_ids
            else {}
        )
        closing_ids = {
            entry_id
            for event in events
            if event.kind == tasks_service.CLOSED_EVIDENCE
            and (entry_id := _uuid(event.ref)) is not None
        }
        closings = (
            {
                str(entry.id): entry
                for entry in session.scalars(
                    select(AuditEntry).where(
                        AuditEntry.id.in_(closing_ids),
                        AuditEntry.kind == tasks_service.CLOSED_EVIDENCE,
                    )
                )
            }
            if closing_ids
            else {}
        )
        activity = []
        for event in events:
            item = ActivityOut.model_validate(event)
            reference = _uuid(event.ref)
            if (closing := closings.get(str(reference))) is not None:
                item.subject = f"Closed by {closing.actor}"
                item.reason = closing.detail.get("reason")
            packet = escalations.get(str(reference))
            if (
                event.kind == "packet:escalation.raised"
                and packet is not None
                and packet.job_id == event.job_id
            ):
                item.subject = packet.payload.get("subject")
                item.reason = packet.payload.get("reason")
            if event.kind == SHADOW_EVIDENCE and reference is not None:
                item.shadow = suppressions.get(str(reference))
            activity.append(item)
        return activity

    return r
