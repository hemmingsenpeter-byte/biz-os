"""A stale form may neither overwrite a correction nor append false training history."""

import pytest
from biz_kernel.approvals import staged
from biz_kernel.approvals.models import Correction, StagedOperation
from biz_kernel.auth import tokens
from biz_kernel.auth.users import create_user
from biz_kernel.policy.types import Action, SideEffect
from biz_kernel.tools.registry import Tool, ToolRegistry
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session


def test_edit_conflict_preserves_recipient_and_correction(client, session) -> None:
    user = create_user(session, "editor@example.invalid", "owner", "Owner")
    client.cookies.set("biz_session", tokens.issue_session(user.id))
    op = staged.stage(
        session,
        Action(
            actor="r",
            tool="mail.send",
            side_effect=SideEffect.EXTERNAL,
            inputs={"to": "wrong@example.invalid", "body": "original"},
        ),
        "owner",
    )
    first = client.post(
        f"/v1/approvals/{op.id}/edit",
        json={
            "version": 1,
            "inputs": {"to": "correct@example.invalid", "body": "original"},
            "reason": "wrong recipient",
            "severity": "policy",
        },
    )
    assert first.status_code == 200 and first.json()["version"] == 2
    second = client.post(
        f"/v1/approvals/{op.id}/edit",
        json={
            "version": 1,
            "inputs": {"to": "wrong@example.invalid", "body": "polite"},
            "reason": "tone",
            "severity": "cosmetic",
        },
    )
    assert second.status_code == 409
    assert session.get(StagedOperation, op.id).inputs["to"] == "correct@example.invalid"
    assert session.scalar(select(func.count()).select_from(Correction)) == 1
    assert client.post(f"/v1/approvals/{op.id}/edit", json={"inputs": {}}).status_code == 422


def test_locked_edit_refreshes_an_identity_map_snapshot(fresh_db: str) -> None:
    from biz_kernel import migrations

    migrations.upgrade(fresh_db)
    engine = create_engine(fresh_db)
    with Session(engine) as first, first.begin():
        op = staged.stage(
            first,
            Action(
                actor="r", tool="mail.send", side_effect=SideEffect.EXTERNAL, inputs={"to": "wrong"}
            ),
            "owner",
        )
        identifier = op.id
    with Session(engine, expire_on_commit=False) as stale:
        snapshot = stale.get(StagedOperation, identifier)
        assert snapshot is not None and snapshot.version == 1
        with Session(engine) as fresh, fresh.begin():
            staged.edit(fresh, identifier, {"to": "correct"}, by="owner", version=1)
        with pytest.raises(staged.StaleVersion):
            staged.edit(stale, identifier, {"to": "wrong"}, by="owner", version=1)
        stale.rollback()
    engine.dispose()


def _revisable(taken: list[tuple[dict, dict]]) -> ToolRegistry:
    """A tool that keeps its own copy of a proposal, and refuses the word "never"."""

    def revise(session: Session, before: dict, after: dict) -> None:
        if "never" in after["body"]:
            raise ValueError("That wording can't be sent")
        taken.append((before, after))

    registry = ToolRegistry()
    registry.register(
        Tool(
            "mail.send",
            "mail",
            SideEffect.EXTERNAL,
            {"type": "object", "required": ["body"], "properties": {"body": {"type": "string"}}},
            lambda session, **kw: "sent",
            revise=revise,
        )
    )
    return registry


def _staged_mail(session: Session) -> StagedOperation:
    inputs = {"body": "original", "idempotency_key": "k-1"}
    action = Action(actor="r", tool="mail.send", side_effect=SideEffect.EXTERNAL, inputs=inputs)
    return staged.stage(session, action, "owner")


def test_a_tool_takes_on_an_edit_with_the_original_key(session: Session) -> None:
    taken: list[tuple[dict, dict]] = []
    op = _staged_mail(session)
    inputs = {"body": "better", "idempotency_key": "someone-else"}
    staged.edit(session, op.id, inputs, by="owner", version=1, registry=_revisable(taken))
    assert taken == [
        (
            {"body": "original", "idempotency_key": "k-1"},
            {"body": "better", "idempotency_key": "k-1"},
        )
    ]
    assert op.status == "pending" and op.approved_by is None  # an edit approves nothing


def test_an_edit_the_tool_refuses_changes_nothing(session: Session) -> None:
    taken: list[tuple[dict, dict]] = []
    op = _staged_mail(session)
    staged.approve(session, op.id, "owner", 1)
    with pytest.raises(staged.InvalidInputs, match="That wording can't be sent"):
        staged.edit(
            session, op.id, {"body": "never"}, by="owner", version=1, registry=_revisable(taken)
        )
    assert (op.version, op.status, op.inputs["body"]) == (1, "approved", "original")
    assert taken == [] and session.scalar(select(func.count()).select_from(Correction)) == 0


def test_saving_without_a_change_asks_nothing_of_the_tool(session: Session) -> None:
    taken: list[tuple[dict, dict]] = []
    op = _staged_mail(session)
    staged.edit(session, op.id, dict(op.inputs), by="owner", version=1, registry=_revisable(taken))
    assert taken == []
