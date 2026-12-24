"""Mail intake that has quietly stopped must not look like a quiet day."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from biz_kernel import db
from biz_kernel.health import Poller, cleared_alerts, open_alerts
from biz_kernel.models_registry import import_all_models
from biz_kernel.runtime import POLLER_FAILED, POLLER_FAILURES, Runtime
from sqlalchemy import create_engine


class Flaky:
    def __init__(self) -> None:
        self.error: Exception | None = None
        self.calls = 0

    def __call__(self) -> int:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return 1


@pytest.fixture
def database(fresh_db: str) -> Any:
    engine = create_engine(fresh_db)
    import_all_models()
    db.Base.metadata.create_all(engine)
    db.configure(fresh_db)
    yield engine
    engine.dispose()


def _runtime(*pollers: Any) -> Runtime:
    parts: list[Any] = [None] * 8
    return Runtime(*parts, pollers=list(pollers))


def _open() -> list[tuple[str, str, str]]:
    with db.session_scope() as s:
        return [(a.kind, a.subject, a.message) for a in open_alerts(s)]


def test_an_outage_alerts_once_and_clears_when_it_passes(database: Any) -> None:
    mail, other = Flaky(), Flaky()
    rt = _runtime(Poller("Collecting new email", mail), Poller("Other work", other))
    assert rt.poll() == 2 and _open() == []

    mail.error = PermissionError("the client secret has expired")
    for _ in range(POLLER_FAILURES - 1):
        assert rt.poll() == 1  # the other poller is never held up
    assert _open() == []  # a blip is not worth waking anyone for
    for _ in range(5):
        rt.poll()
    ((kind, subject, message),) = _open()
    assert (kind, subject) == (POLLER_FAILED, "Collecting new email")
    assert "client secret has expired" in message

    mail.error = None
    rt.poll()
    assert _open() == []
    with db.session_scope() as s:
        assert [a.cleared_by for a in cleared_alerts(s)] == ["system"]


def test_an_alert_from_before_a_restart_clears_on_the_first_success(database: Any) -> None:
    mail = Flaky()
    mail.error = ConnectionError("down")
    before = _runtime(Poller("Collecting new email", mail))
    for _ in range(POLLER_FAILURES):
        before.poll()
    assert len(_open()) == 1
    mail.error = None
    _runtime(Poller("Collecting new email", mail)).poll()  # a new process
    assert _open() == []


def test_a_database_fault_while_alerting_never_stops_the_heartbeat(
    database: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    broken, fine = Flaky(), Flaky()
    broken.error = ValueError("bad")

    def no_database() -> Any:
        raise RuntimeError("database is away")

    monkeypatch.setattr("biz_kernel.runtime.db.session_scope", no_database)
    rt = _runtime(broken, fine)
    for _ in range(POLLER_FAILURES + 1):
        assert rt.poll() == 1
