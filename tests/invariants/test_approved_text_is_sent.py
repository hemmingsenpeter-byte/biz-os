"""What the approver approved is what goes out: the outbox may never drift from it."""

from __future__ import annotations

from typing import Any

import pytest
from biz_cap_comms.models import Outbox
from biz_cap_comms.tools import register
from biz_kernel.approvals import staged
from biz_kernel.policy.engine import PolicyEngine
from biz_kernel.policy.types import SideEffect
from biz_kernel.tools.registry import ToolRegistry
from biz_port_fakes import FakeMail, FakeTelephony
from sqlalchemy.orm import Session

TO = "lead@example.com"


def _waiting(session: Session) -> tuple[ToolRegistry, PolicyEngine, FakeMail, Any]:
    mail, registry = FakeMail(), ToolRegistry()
    register(registry, {"mail": mail, "telephony": FakeTelephony()})
    policy = PolicyEngine({"authority": {"default": "owner"}}, registry)
    made = registry.get("comms.draft").fn(
        session, channel="mail", to=TO, subject="Hello", body="First words", expected_to=TO
    )
    registry.get("comms.queue").fn(session, message_id=made["message_id"])
    args = {
        "message_id": made["message_id"],
        "to": TO,
        "subject": "Hello",
        "body": "First words",
        "idempotency_key": "k-1",
    }
    op = staged.run_or_stage(session, registry, policy, "role", "comms.send", args, "sending")
    assert isinstance(op, staged.StagedOperation)
    assert registry.get("comms.send").side_effect is SideEffect.EXTERNAL
    return registry, policy, mail, op


def test_the_edited_text_is_the_text_that_goes(session: Session) -> None:
    registry, policy, mail, op = _waiting(session)
    changed = {**op.inputs, "body": "Better words"}
    staged.edit(session, op.id, changed, by="owner", version=1, registry=registry)
    with pytest.raises(staged.NotApproved):  # an edit is not an approval
        staged.execute(session, op.id, registry, policy)
    staged.approve(session, op.id, "owner", 2)
    staged.execute(session, op.id, registry, policy)
    assert [m.body for m in mail.sent] == ["Better words"]


def test_an_outbox_changed_behind_the_approval_is_never_sent(session: Session) -> None:
    registry, policy, mail, op = _waiting(session)
    staged.approve(session, op.id, "owner", 1)
    row = session.query(Outbox).one()
    row.body = "Words nobody approved"
    session.flush()
    with pytest.raises(PermissionError, match="differs from the approved message"):
        staged.execute(session, op.id, registry, policy)
    assert mail.sent == []


def test_a_message_that_went_out_can_no_longer_be_edited(session: Session) -> None:
    registry, policy, mail, op = _waiting(session)
    session.query(Outbox).one().status = "sent"
    with pytest.raises(staged.InvalidInputs, match="already sent"):
        staged.edit(
            session,
            op.id,
            {**op.inputs, "body": "Too late"},
            by="owner",
            version=1,
            registry=registry,
        )
