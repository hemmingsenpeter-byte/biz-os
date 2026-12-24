"""One open alert per problem: raised once, cleared by the owner or by recovery, kept for ever."""

from datetime import UTC, datetime, timedelta

from biz_kernel.budgets import BudgetBook
from biz_kernel.health import (
    RECOVERED,
    check_missed,
    clear_alert,
    clear_subject,
    cleared_alerts,
    open_alerts,
    raise_alert,
    register_schedule,
    report_run,
    retire_schedules,
)
from biz_kernel.heartbeats import enqueue, run_heartbeat

T0 = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
FIVE = timedelta(minutes=5)
LATE = 2 * FIVE + timedelta(minutes=1)  # past the second cycle and its grace


def test_a_recurring_problem_alerts_again_once_the_first_alert_is_cleared(session):
    first = raise_alert(session, "k", "s", "down", T0, recurring=True)
    assert first is not None
    assert raise_alert(session, "k", "s", "still down", T0 + FIVE, recurring=True) is None
    clear_alert(session, first, "owner", T0 + FIVE)
    assert (first.cleared_by, first.cleared_at) == ("owner", T0 + FIVE)
    again = raise_alert(session, "k", "s", "down again", T0 + 2 * FIVE, recurring=True)
    assert again is not None and open_alerts(session) == [again]
    assert cleared_alerts(session) == [first]


def test_clearing_twice_keeps_who_cleared_it_first(session):
    alert = raise_alert(session, "k", "s", "m", T0)
    clear_alert(session, alert, "owner", T0)
    clear_alert(session, alert, "someone else", T0 + FIVE)
    assert (alert.cleared_by, alert.cleared_at) == ("owner", T0)
    assert clear_subject(session, "k", "s", "owner", T0) == 0


def test_missed_runs_clear_themselves_when_the_schedule_runs_again(session):
    register_schedule(session, "heartbeat:a", FIVE, T0)
    register_schedule(session, "heartbeat:ab", FIVE, T0)
    assert len(check_missed(session, T0 + LATE)) == 2
    report_run(session, "heartbeat:a", False, T0 + LATE)
    assert len(open_alerts(session)) == 2  # a failed run is not a recovery
    report_run(session, "heartbeat:a", True, T0 + 3 * FIVE)
    (left,) = open_alerts(session)
    assert left.subject.startswith("heartbeat:ab@")  # a longer name is another schedule
    assert [a.cleared_by for a in cleared_alerts(session)] == [RECOVERED]


def test_a_role_held_by_its_budget_is_not_reported_as_missed_every_cycle(session):
    """Before: the held role never reported a run, so every cycle raised a new alert."""
    book = BudgetBook({"sales": 1})
    register_schedule(session, "heartbeat:sales", FIVE, T0)
    book.charge(session, "sales", 1, "model", None, T0)
    enqueue(session, "sales", "x", T0)
    for n in range(1, 13):  # an hour of five-minute heartbeats
        now = T0 + n * FIVE
        assert run_heartbeat(session, lambda *_: None, book, lambda s: None, now) == []
        check_missed(session, now)
    kinds = [a.kind for a in open_alerts(session)]
    assert "schedule.missed" not in kinds
    assert kinds.count("budget.stopped") == 1  # the real reason, said once


def test_a_retired_role_stops_alerting(session):
    register_schedule(session, "heartbeat:gone", FIVE, T0)
    register_schedule(session, "heartbeat:kept", FIVE, T0)
    register_schedule(session, "nightly", FIVE, T0)
    assert len(check_missed(session, T0 + LATE)) == 3
    now = T0 + LATE
    assert retire_schedules(session, "heartbeat:", {"heartbeat:kept"}, now) == ["heartbeat:gone"]
    assert sorted(a.subject.split("@")[0] for a in open_alerts(session)) == [
        "heartbeat:kept",
        "nightly",
    ]
    raised = check_missed(session, T0 + 3 * FIVE + timedelta(minutes=1))
    assert not [a for a in raised if "gone" in a.subject]
