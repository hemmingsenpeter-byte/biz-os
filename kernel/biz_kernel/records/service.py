"""Where a task stands, and how the owner closes one that no role will finish.

A run that escalates, fails, is rejected or is suppressed leaves its task open for the
owner. Closing says the owner dealt with it. It is never `done`: that status needs the
task's declared evidence (biz_kernel.evidence), which a person's say-so is not.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from typing import Literal

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from biz_kernel.audit.log import record
from biz_kernel.db import utcnow
from biz_kernel.evidence import service as evidence
from biz_kernel.evidence.models import EvidenceEvent
from biz_kernel.health.service import clear_subject
from biz_kernel.packets.bus import Packet
from biz_kernel.records.models import Task
from biz_kernel.workflows.models import SopRun
from biz_kernel.workflows.versions import ACTIVE, unfinished

CLOSED = "cancelled"
CLOSED_EVIDENCE = "task.closed"
RUN_FAILED = "sop.failed"

# done | closed: finished. waiting: on an approval. working: a role has it. needs_owner:
# still open and no role is working on it, so nothing more happens until the owner acts.
TaskState = Literal["done", "closed", "waiting", "working", "needs_owner"]


class CannotClose(Exception):
    pass


def latest_runs(session: Session, task_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, SopRun]:
    """The newest run linked to each task, for the tasks that have one."""
    if not task_ids:
        return {}
    runs = session.scalars(
        select(SopRun)
        .where(SopRun.task_id.in_(list(task_ids)))
        .order_by(SopRun.started_at, SopRun.id)
    )
    return {run.task_id: run for run in runs if run.task_id is not None}


def handover_reasons(session: Session, task_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Why a role handed each task to the owner: the reason on its newest escalation."""
    if not task_ids:
        return {}
    rows = session.execute(
        select(EvidenceEvent.task_id, Packet.payload["reason"].astext)
        .join(Packet, cast(Packet.id, String) == EvidenceEvent.ref)
        .where(
            EvidenceEvent.task_id.in_(list(task_ids)),
            EvidenceEvent.kind == "packet:escalation.raised",
        )
        .order_by(EvidenceEvent.at, EvidenceEvent.id)
    )
    return {task_id: reason for task_id, reason in rows if reason}


def state_of(task: Task, run: SopRun | None) -> TaskState:
    if task.status == "done":
        return "done"
    if task.status == CLOSED:
        return "closed"
    if run is not None and unfinished(run):
        return "waiting" if run.status == "waiting" else "working"
    return "needs_owner"


def count_needing_owner(session: Session) -> int:
    active = select(SopRun.id).where(
        SopRun.task_id == Task.id, SopRun.finished_at.is_(None), SopRun.status.in_(ACTIVE)
    )
    return int(
        session.scalar(
            select(func.count()).select_from(Task).where(Task.status == "open", ~active.exists())
        )
        or 0
    )


def close_task(session: Session, task_id: uuid.UUID, by: str, reason: str) -> Task:
    """Close an open task with a reason, and clear the alerts about its failed runs."""
    reason = reason.strip()
    if not reason:
        raise CannotClose("say in one line how this was dealt with")
    task = session.scalar(
        select(Task)
        .where(Task.id == task_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if task is None:
        raise LookupError(task_id)
    if task.status != "open":
        raise CannotClose(f"this task is already {task.status}")
    runs = list(session.scalars(select(SopRun).where(SopRun.task_id == task_id)))
    if any(unfinished(run) for run in runs):
        raise CannotClose("a role is still working on this task: decide its request first")
    task.status = CLOSED
    session.flush()
    entry = record(session, by, CLOSED_EVIDENCE, str(task.id), reason=reason)
    evidence.note(session, CLOSED_EVIDENCE, str(entry.id), job_id=None, task_id=task.id)
    for run in runs:
        clear_subject(session, RUN_FAILED, run.id, by, utcnow())
    return task
