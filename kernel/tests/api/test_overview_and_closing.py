"""The console's health light, alert clearing, task state, sources and closing a task."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from biz_kernel.audit.log import AuditEntry
from biz_kernel.auth import tokens
from biz_kernel.auth.users import create_user
from biz_kernel.control import service as control
from biz_kernel.db import utcnow
from biz_kernel.evidence.models import EvidenceEvent
from biz_kernel.health import open_alerts, raise_alert, register_schedule, report_run
from biz_kernel.packets.bus import Packet
from biz_kernel.records.models import Task
from biz_kernel.workflows.models import SopRun
from sqlalchemy import select


@pytest.fixture
def as_user(client, session):
    def sign_in(role: str):
        user = create_user(session, f"{role}-{uuid.uuid4().hex[:6]}@example.invalid", role, role)
        client.cookies.set("biz_session", tokens.issue_session(user.id))
        return user

    return sign_in


def _task(session, status: str | None = None, *, title: str = "Work", **task) -> tuple[Task, str]:
    row = Task(title=title, **task)
    session.add(row)
    session.flush()
    run_id = f"role:sop:{uuid.uuid4()}"
    if status is not None:
        active = status in ("running", "waiting", "paused", "budget_stopped")
        session.add(
            SopRun(
                id=run_id,
                role="role",
                sop="sop",
                task_id=row.id,
                status=status,
                finished_at=None if active else utcnow(),
            )
        )
        session.flush()
    return row, run_id


@pytest.mark.parametrize(
    ("run_status", "state"),
    [
        ("waiting", "waiting"),
        ("running", "working"),
        ("paused", "working"),
        ("budget_stopped", "working"),
        ("escalated", "needs_owner"),
        ("failed", "needs_owner"),
        ("rejected", "needs_owner"),
        ("shadowed", "needs_owner"),
        (None, "needs_owner"),
    ],
)
def test_task_state_says_who_has_it(client, session, as_user, run_status, state) -> None:
    as_user("staff")
    task, _ = _task(session, run_status)
    body = client.get(f"/v1/tasks/{task.id}").json()
    assert (body["state"], body["run_status"], body["status"]) == (state, run_status, "open")
    assert body["created_at"] is not None
    expected = 1 if state == "needs_owner" else 0
    assert client.get("/v1/overview").json()["tasks_needing_owner"] == expected


def test_tasks_are_listed_open_first_then_newest(client, session, as_user) -> None:
    as_user("staff")
    session.add(Task(title="finished", status="cancelled"))
    session.flush()
    for title in ("older", "newer"):
        _task(session, "escalated", title=title)
    listed = client.get("/v1/tasks").json()
    assert [t["title"] for t in listed] == ["newer", "older", "finished"]
    assert listed[-1]["state"] == "closed"
    assert [t["title"] for t in client.get("/v1/tasks", params={"limit": 1}).json()] == ["newer"]
    assert client.get("/v1/tasks", params={"limit": -1}).status_code == 422


def test_the_owner_closes_a_task_with_a_reason(client, session, as_user) -> None:
    owner = as_user("owner")
    task, run_id = _task(session, "failed")
    raise_alert(session, "sop.failed", run_id, "role could not finish sop", utcnow())
    (alert,) = client.get("/v1/health/alerts").json()
    assert (alert["task_id"], alert["task_title"]) == (str(task.id), "Work")

    assert client.post(f"/v1/tasks/{task.id}/close", json={"reason": "  "}).status_code == 409
    closed = client.post(f"/v1/tasks/{task.id}/close", json={"reason": " Rang them myself "})
    assert closed.status_code == 200
    assert (closed.json()["status"], closed.json()["state"]) == ("cancelled", "closed")

    (event,) = client.get(f"/v1/tasks/{task.id}/activity").json()
    assert event["kind"] == "task.closed"
    assert (event["subject"], event["reason"]) == ("Closed by owner", "Rang them myself")
    entry = session.scalar(select(AuditEntry).where(AuditEntry.kind == "task.closed"))
    assert entry.actor == "owner" and entry.detail["reason"] == "Rang them myself"
    assert open_alerts(session) == []  # the failure is dealt with too
    assert client.post(f"/v1/tasks/{task.id}/close", json={"reason": "again"}).status_code == 409
    assert owner.role == "owner"


@pytest.mark.parametrize("run_status", ["running", "waiting", "paused", "budget_stopped"])
def test_a_task_a_role_still_has_cannot_be_closed(client, session, as_user, run_status) -> None:
    as_user("owner")
    task, _ = _task(session, run_status)
    refused = client.post(f"/v1/tasks/{task.id}/close", json={"reason": "done"})
    assert refused.status_code == 409 and "still working" in refused.json()["detail"]
    assert session.get(Task, task.id).status == "open"
    assert session.scalars(select(EvidenceEvent)).all() == []


def test_staff_see_but_do_not_close_or_clear(client, session, as_user) -> None:
    as_user("staff")
    task, _ = _task(session, "escalated")
    alert = raise_alert(session, "k", "s", "m", utcnow())
    assert client.post(f"/v1/tasks/{task.id}/close", json={"reason": "x"}).status_code == 403
    assert client.post(f"/v1/health/alerts/{alert.id}/clear").status_code == 403
    assert len(client.get("/v1/health/alerts").json()) == 1
    client.cookies.clear()
    assert client.get("/v1/overview").status_code == 401
    assert client.get(f"/v1/tasks/{task.id}/source").status_code == 401


def test_clearing_an_alert_keeps_it_on_record(client, session, as_user) -> None:
    as_user("owner")
    alert = raise_alert(session, "k", "s", "m", utcnow())
    body = client.post(f"/v1/health/alerts/{alert.id}/clear").json()
    assert body["cleared_by"] == "owner" and body["cleared_at"]
    assert client.get("/v1/health/alerts").json() == []
    (kept,) = client.get("/v1/health/alerts", params={"cleared": True}).json()
    assert kept["id"] == str(alert.id)
    assert client.post(f"/v1/health/alerts/{alert.id}/clear").status_code == 200  # a repeat is fine
    audits = session.scalars(select(AuditEntry).where(AuditEntry.kind == "alert")).all()
    assert len(audits) == 1
    assert client.post(f"/v1/health/alerts/{uuid.uuid4()}/clear").status_code == 404


def test_overview_reports_the_worker(client, session, as_user) -> None:
    as_user("staff")
    assert client.get("/v1/overview").json()["worker"] == "unknown"
    now = utcnow()
    register_schedule(session, "heartbeat:a", timedelta(minutes=5), now - timedelta(hours=1))
    report_run(session, "heartbeat:a", True, now - timedelta(minutes=6))
    assert client.get("/v1/overview").json()["worker"] == "ok"
    report_run(session, "heartbeat:a", True, now - timedelta(minutes=13))
    assert client.get("/v1/overview").json()["worker"] == "late"
    control.pause(session, "owner", "holiday")
    body = client.get("/v1/overview").json()
    assert (body["paused"], body["worker"]) == (True, "ok")  # paused on purpose, not broken


def test_source_is_what_started_the_task(client, session, as_user) -> None:
    as_user("staff")
    packet = Packet(
        type="service_request.received",
        schema_version=1,
        from_part="t",
        summary="Leaking tap",
        payload={"body": "It is leaking again"},
    )
    session.add(packet)
    session.flush()
    task, _ = _task(session, source_packet_id=packet.id)
    body = client.get(f"/v1/tasks/{task.id}/source").json()
    assert body["type"] == "service_request.received"
    assert body["payload"] == {"body": "It is leaking again"}
    bare, _ = _task(session)
    assert client.get(f"/v1/tasks/{bare.id}/source").json() is None
    assert client.get(f"/v1/tasks/{uuid.uuid4()}/source").status_code == 404


def test_a_handed_over_task_says_why(client, session, as_user) -> None:
    from biz_kernel.evidence import service as evidence

    as_user("staff")
    task, _ = _task(session, "escalated")
    for reason in ("first", "They gave no email address"):
        packet = Packet(
            type="escalation.raised", schema_version=1, from_part="r", payload={"reason": reason}
        )
        session.add(packet)
        session.flush()
        evidence.note(session, "packet:escalation.raised", str(packet.id), task_id=task.id)
    other, _ = _task(session, "failed")
    listed = {t["id"]: t["reason"] for t in client.get("/v1/tasks").json()}
    assert listed == {str(task.id): "They gave no email address", str(other.id): None}
    assert client.get(f"/v1/tasks/{task.id}").json()["reason"] == "They gave no email address"
