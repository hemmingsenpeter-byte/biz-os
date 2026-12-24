"""Register schedules, report runs, raise alerts for missed or failed runs."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from biz_kernel.health.models import Alert, Schedule

RECOVERED = "system"  # cleared_by when the condition passed on its own
MISSED, FAILED = "schedule.missed", "schedule.failed"
BACKUP, BACKUP_EVERY = "backup", timedelta(days=1)  # reported by `biz backup-report`


class Alerter(Protocol):
    """Delivers a new alert (text message, daily brief)."""

    def notify(self, alert: Alert) -> None: ...


def raise_alert(
    session: Session,
    kind: str,
    subject: str,
    message: str,
    now: datetime,
    alerter: Alerter | None = None,
    *,
    recurring: bool = False,
) -> Alert | None:
    """Create an alert unless one with the same kind and subject already exists.

    `recurring` is for a condition that can come back (a provider outage): only an open
    alert suppresses a new one, so a second outage is reported after the first was cleared.
    """
    q = select(Alert.id).where(Alert.kind == kind, Alert.subject == subject)
    if recurring:
        q = q.where(Alert.acknowledged.is_(False))
    if session.scalar(q.limit(1)) is not None:
        return None
    alert = Alert(kind=kind, subject=subject, message=message, at=now)
    session.add(alert)
    session.flush()
    if alerter is not None:
        alerter.notify(alert)
    return alert


def clear_alert(session: Session, alert: Alert, by: str, now: datetime) -> Alert:
    """Take one alert off the open list. The row and who cleared it are kept."""
    if not alert.acknowledged:
        alert.acknowledged, alert.cleared_at, alert.cleared_by = True, now, by
        session.flush()
    return alert


def clear_subject(session: Session, kind: str, subject: str, by: str, now: datetime) -> int:
    """Clear every open alert of this kind about `subject`. Returns how many."""
    rows = session.scalars(
        select(Alert).where(
            Alert.kind == kind, Alert.subject == subject, Alert.acknowledged.is_(False)
        )
    ).all()
    for alert in rows:
        clear_alert(session, alert, by, now)
    return len(rows)


def _schedule_alerts(session: Session, name: str) -> list[Alert]:
    """Open missed or failed-run alerts about one schedule (subject "<name>@<when>")."""
    return list(
        session.scalars(
            select(Alert).where(
                Alert.kind.in_((MISSED, FAILED)),
                Alert.subject.startswith(f"{name}@", autoescape=True),
                Alert.acknowledged.is_(False),
            )
        )
    )


def register_schedule(session: Session, name: str, every: timedelta, now: datetime) -> Schedule:
    """Idempotent: updates the cadence of an existing schedule."""
    sched = session.scalar(select(Schedule).where(Schedule.name == name))
    if sched is None:
        sched = Schedule(name=name, every_seconds=int(every.total_seconds()), registered_at=now)
        session.add(sched)
    else:
        sched.every_seconds = int(every.total_seconds())
    session.flush()
    return sched


def report_run(session: Session, name: str, ok: bool, now: datetime) -> Schedule:
    sched = session.scalar(select(Schedule).where(Schedule.name == name))
    if sched is None:
        raise KeyError(f"unknown schedule {name!r}")
    sched.last_run_at = now
    sched.last_ok = ok
    if ok:  # it is running again, so earlier misses need nobody's attention
        for alert in _schedule_alerts(session, name):
            clear_alert(session, alert, RECOVERED, now)
    session.flush()
    return sched


def retire_schedules(session: Session, prefix: str, keep: set[str], now: datetime) -> list[str]:
    """Drop schedules under `prefix` that nothing runs any more, and clear their alerts.

    A role taken out of the composition leaves its schedule row behind. Without this it
    would be reported as missed on every cycle, for ever.
    """
    gone = [
        sched
        for sched in session.scalars(
            select(Schedule).where(Schedule.name.startswith(prefix, autoescape=True))
        )
        if sched.name not in keep
    ]
    for sched in gone:
        for alert in _schedule_alerts(session, sched.name):
            clear_alert(session, alert, RECOVERED, now)
        session.delete(sched)
    session.flush()
    return sorted(sched.name for sched in gone)


def check_missed(
    session: Session,
    now: datetime,
    grace: timedelta | None = None,
    alerter: Alerter | None = None,
) -> list[Alert]:
    """Alert once per missed cycle, and once per failed run. Default grace is 10% of the cycle."""
    raised: list[Alert] = []
    for sched in session.scalars(select(Schedule).order_by(Schedule.name)):
        every = timedelta(seconds=sched.every_seconds)
        slack = grace if grace is not None else every / 10
        base = sched.last_run_at or sched.registered_at
        cycles = (now - base) // every if every else 0
        due = base + every * max(cycles, 1)
        alert: Alert | None = None
        if now > due + slack:
            alert = raise_alert(
                session,
                MISSED,
                f"{sched.name}@{due.isoformat()}",
                f"{sched.name} should have run by {due.isoformat()} and has not",
                now,
                alerter,
            )
        elif sched.last_ok is False and sched.last_run_at is not None:
            alert = raise_alert(
                session,
                FAILED,
                f"{sched.name}@{sched.last_run_at.isoformat()}",
                f"{sched.name} failed at {sched.last_run_at.isoformat()}",
                now,
                alerter,
            )
        if alert is not None:
            raised.append(alert)
    return raised


def open_alerts(session: Session) -> list[Alert]:
    return list(
        session.scalars(select(Alert).where(Alert.acknowledged.is_(False)).order_by(Alert.at))
    )


def cleared_alerts(session: Session, limit: int = 20) -> list[Alert]:
    """Most recently cleared first."""
    return list(
        session.scalars(
            select(Alert)
            .where(Alert.acknowledged.is_(True))
            .order_by(Alert.cleared_at.desc().nulls_last(), Alert.at.desc())
            .limit(limit)
        )
    )


def newest_run(session: Session, prefix: str) -> datetime | None:
    """When any schedule under `prefix` last ran: the worker's sign of life."""
    return session.scalar(
        select(func.max(Schedule.last_run_at)).where(
            Schedule.name.startswith(prefix, autoescape=True)
        )
    )
