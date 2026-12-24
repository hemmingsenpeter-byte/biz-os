"""Staged operations: exact-input approval, version pinning, run exactly once."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

import jsonschema
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from biz_kernel.approvals import autonomy
from biz_kernel.approvals.models import SEVERITIES, Correction, StagedOperation
from biz_kernel.audit.log import record
from biz_kernel.control import service as control
from biz_kernel.db import utcnow
from biz_kernel.policy.types import Action, Deny, NeedsApproval
from biz_kernel.tools.registry import CallResult, PolicyChecker, ToolRegistry
from biz_kernel.tools.shadow import SHADOW_REASON, Suppression

OWNER = "owner"
IDEMPOTENCY_KEY = "idempotency_key"
SHADOWED = "shadowed"  # terminal: shadow mode suppressed the approved operation
TERMINAL = ("executed", "rejected", SHADOWED)


class ApprovalError(Exception):
    pass


class StaleVersion(ApprovalError):
    pass


class InvalidInputs(ApprovalError):
    """An edit the tool itself would refuse. Said now, not after the owner has approved it."""


class NotApproved(ApprovalError):
    pass


class NotAuthorised(ApprovalError):
    pass


class AlreadyExecuted(ApprovalError):
    def __init__(self, op: StagedOperation) -> None:
        super().__init__(f"operation {op.id} already executed")
        self.op = op
        self.result = op.result


def digest(inputs: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()


def _json(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _locked(session: Session, op_id: uuid.UUID) -> StagedOperation:
    op = session.scalar(
        select(StagedOperation)
        .where(StagedOperation.id == op_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if op is None:
        raise ApprovalError(f"no staged operation {op_id}")
    return op


def stage(session: Session, action: Action, approver: str, reason: str = "") -> StagedOperation:
    inputs = _json(action.inputs)
    op = StagedOperation(
        actor=action.actor,
        tool=action.tool,
        inputs=inputs,
        inputs_sha256=digest(inputs),
        version=1,
        approver=approver,
        status="pending",
        decision_type=action.decision_type,
        reason=reason,
    )
    session.add(op)
    session.flush()
    record(
        session,
        action.actor,
        "approval",
        str(op.id),
        event="staged",
        tool=op.tool,
        approver=approver,
        version=1,
        sha256=op.inputs_sha256,
    )
    return op


def _only_cosmetic_edits(session: Session, op: StagedOperation) -> bool:
    """True when the approved version differs from the draft only by cosmetic corrections.

    Every edit since version 1 must be a recorded correction tagged cosmetic. An edit that
    left no correction (the role's own, an unattributed one) or an untagged, factual or
    policy correction breaks the promotion streak.
    """
    edits = op.version - 1
    if edits == 0:
        return True
    severities = list(session.scalars(select(Correction.severity).where(Correction.op_id == op.id)))
    return len(severities) == edits and all(s == "cosmetic" for s in severities)


def approve(session: Session, op_id: uuid.UUID, by: str, version: int) -> StagedOperation:
    """Approve exactly `version`. The approver (or owner) may approve; never the actor.

    Nothing is approved while the kill switch is on (raises control.Paused).
    """
    op = _locked(session, op_id)
    if op.status != "pending":
        raise ApprovalError(f"operation is {op.status}, not pending")
    if version != op.version:
        raise StaleVersion(f"approval names version {version}, current is {op.version}")
    if by == op.actor or by not in (op.approver, OWNER):
        raise NotAuthorised(f"{by} may not approve this operation")
    # After the row lock, never before: a pause must not wait behind an approval that is
    # itself waiting on a row. From here to commit no pause can land.
    control.admit(session, "resume before approving")
    op.status, op.approved_by = "approved", by
    op.approved_version, op.approved_sha256 = op.version, op.inputs_sha256
    if op.decision_type:
        autonomy.record_approval(
            session, op.actor, op.decision_type, unchanged=_only_cosmetic_edits(session, op)
        )
    session.flush()
    record(
        session,
        by,
        "approval",
        str(op.id),
        event="approved",
        version=op.version,
        sha256=op.approved_sha256,
    )
    return op


def check_inputs(registry: ToolRegistry, tool: str, inputs: dict[str, Any]) -> None:
    """Raise InvalidInputs unless the tool would accept these arguments."""
    known = registry.tools.get(tool)
    if known is None:
        return  # no longer loaded: execute refuses it by its own rule
    error = jsonschema.exceptions.best_match(
        jsonschema.Draft202012Validator(known.schema).iter_errors(inputs)
    )
    if error is not None:
        where = ".".join(str(part) for part in error.absolute_path)
        raise InvalidInputs(f"{where}: {error.message}" if where else error.message)


def _revise(
    session: Session, registry: ToolRegistry, op: StagedOperation, inputs: dict[str, Any]
) -> None:
    known = registry.tools.get(op.tool)
    if known is None or inputs == op.inputs:
        return
    for name in known.fixed:
        if inputs.get(name) != op.inputs.get(name):
            raise InvalidInputs(f'"{name}" can\'t be changed here. Reject this one instead')
    if known.revise is None:
        return
    try:
        with session.begin_nested():  # a refused edit leaves the tool's copy as it was
            known.revise(session, dict(op.inputs), dict(inputs))
    except (ValueError, LookupError) as exc:
        raise InvalidInputs(str(exc)) from exc


def edit(
    session: Session,
    op_id: uuid.UUID,
    new_inputs: dict[str, Any],
    by: str = "",
    reason: str = "",
    severity: str | None = None,
    *,
    version: int,
    registry: ToolRegistry | None = None,
) -> StagedOperation:
    """Change inputs: bumps the version and clears any approval.

    With a `registry`, inputs the tool would refuse are refused here (InvalidInputs), and a
    tool that keeps its own copy of the proposal takes on the edit (`Tool.revise`). Either
    way nothing runs: the new version still needs its own approval.

    `version` is the version the editor saw. When it is no longer current, the edit is
    refused (StaleVersion), so two people editing at once can't overwrite each other.

    An edit by anyone but the proposing role is a correction: the draft, the edit, the
    reason and its severity (cosmetic, factual or policy) are kept as training data.

    The operation's idempotency key is not the editor's to change: every version carries
    the original key, so the send ledgers dedupe and an edit can never cause a second send.
    """
    if severity is not None and severity not in SEVERITIES:
        raise ApprovalError(f"severity must be one of {', '.join(SEVERITIES)}")
    op = _locked(session, op_id)
    if version != op.version:
        raise StaleVersion(f"edit names version {version}, current is {op.version}")
    if op.status not in ("pending", "approved"):
        raise ApprovalError(f"operation is {op.status}, cannot edit")
    inputs = _json(new_inputs)
    if IDEMPOTENCY_KEY in op.inputs:
        inputs[IDEMPOTENCY_KEY] = op.inputs[IDEMPOTENCY_KEY]
    if registry is not None:
        check_inputs(registry, op.tool, inputs)
        _revise(session, registry, op, inputs)
    if by and by != op.actor and inputs != op.inputs:
        session.add(
            Correction(
                op_id=op.id,
                actor=op.actor,
                tool=op.tool,
                decision_type=op.decision_type,
                from_version=op.version,
                to_version=op.version + 1,
                before=op.inputs,
                after=inputs,
                by=by,
                reason=reason,
                severity=severity,
                at=func.clock_timestamp(),  # the database's clock orders corrections
            )
        )
    op.inputs, op.inputs_sha256 = inputs, digest(inputs)
    op.version += 1
    op.status = "pending"
    op.approved_by = op.approved_version = op.approved_sha256 = None
    session.flush()
    record(
        session,
        by or op.actor,
        "approval",
        str(op.id),
        event="edited",
        version=op.version,
        sha256=op.inputs_sha256,
        reason=reason,
        severity=severity,
    )
    return op


def reject(session: Session, op_id: uuid.UUID, by: str, reason: str = "") -> StagedOperation:
    op = _locked(session, op_id)
    if op.status in TERMINAL:
        raise ApprovalError(f"operation is {op.status}")
    op.status = "rejected"
    op.approved_by = op.approved_version = op.approved_sha256 = None
    session.flush()
    record(session, by, "approval", str(op.id), event="rejected", reason=reason)
    return op


def execute(
    session: Session, op_id: uuid.UUID, registry: ToolRegistry, policy: PolicyChecker
) -> CallResult:
    """Run exactly the approved inputs, once. A second call raises AlreadyExecuted.

    In shadow mode the approved operation is suppressed instead, and that is terminal: the
    operation leaves the queue and never runs, whatever the mode later. A repeat call
    returns the original suppression without recording another.
    """
    op = _locked(session, op_id)
    if op.status == "executed":
        raise AlreadyExecuted(op)
    if op.status == SHADOWED:
        return _shadowed(op)
    if op.status != "approved" or op.approved_version != op.version:
        raise NotApproved(f"operation is {op.status}")
    if digest(op.inputs) != op.inputs_sha256 or op.inputs_sha256 != op.approved_sha256:
        raise NotApproved("inputs do not match the approved version")
    suppressed = registry.suppress_in_shadow(
        session,
        actor=op.actor,
        name=op.tool,
        args=op.inputs,
        decision_type=op.decision_type,
        policy=policy,
        pre_approved=True,
        staged_op_id=str(op.id),
    )
    if suppressed is not None:
        assert suppressed.suppression is not None
        # Same transaction as the suppression record: both commit, or neither does.
        op.status = SHADOWED
        op.result = {SHADOWED: {"audit_id": str(suppressed.suppression.audit_id)}}
        session.flush()
        record(
            session,
            op.actor,
            "approval",
            str(op.id),
            event=SHADOWED,
            version=op.version,
            sha256=op.inputs_sha256,
            audit_id=str(suppressed.suppression.audit_id),
        )
        return suppressed
    action = Action(
        actor=op.actor,
        tool=op.tool,
        side_effect=registry.get(op.tool).side_effect,
        inputs=op.inputs,
        decision_type=op.decision_type,
        inner=registry.get(op.tool).inner,
        amount=op.inputs.get("amount"),
    )
    verdict = policy.check(session, action)  # approval satisfies the gate, not a hard rule
    if isinstance(verdict, Deny):
        record(session, op.actor, "approval", str(op.id), event="blocked", reason=verdict.reason)
        return CallResult(verdict)
    result = registry.call(
        session,
        policy,
        actor=op.actor,
        name=op.tool,
        args=dict(op.inputs),
        decision_type=op.decision_type,
        pre_approved=True,
    )
    if not result.ran:
        return result
    op.status, op.executed_at = "executed", utcnow()
    op.result = _json({"output": result.output})
    session.flush()
    record(
        session,
        op.actor,
        "approval",
        str(op.id),
        event="executed",
        version=op.version,
        sha256=op.inputs_sha256,
    )
    return result


def _shadowed(op: StagedOperation) -> CallResult:
    audit_id = ((op.result or {}).get(SHADOWED) or {}).get("audit_id")
    if not isinstance(audit_id, str):
        raise NotApproved("operation was shadowed without a suppression record")
    return CallResult(Deny(SHADOW_REASON), suppression=Suppression(uuid.UUID(audit_id)))


def run_or_stage(
    session: Session,
    registry: ToolRegistry,
    policy: PolicyChecker,
    actor: str,
    name: str,
    args: dict[str, Any],
    decision_type: str | None = None,
) -> CallResult | StagedOperation:
    """Call the tool; if policy wants approval, stage it instead and return the operation."""
    result = registry.call(
        session, policy, actor=actor, name=name, args=args, decision_type=decision_type
    )
    if isinstance(result.decision, NeedsApproval):
        tool = registry.get(name)
        action = Action(
            actor=actor,
            tool=name,
            side_effect=tool.side_effect,
            inputs=args,
            decision_type=decision_type,
            inner=tool.inner,
            amount=args.get("amount"),
        )
        return stage(session, action, result.decision.approver, result.decision.reason)
    return result


def corrections(session: Session, limit: int = 100) -> list[Correction]:
    """Newest first."""
    newest = (Correction.at.desc(), Correction.id.desc())
    return list(session.scalars(select(Correction).order_by(*newest).limit(limit)))


def pending(session: Session, approver: str | None = None) -> list[StagedOperation]:
    """Approval queue: operations awaiting approval (or approved but not yet run)."""
    q = select(StagedOperation).where(StagedOperation.status.in_(("pending", "approved")))
    if approver:
        q = q.where(StagedOperation.approver == approver)
    return list(session.scalars(q.order_by(StagedOperation.created_at)))


__all__ = [
    "AlreadyExecuted",
    "ApprovalError",
    "InvalidInputs",
    "NotApproved",
    "StaleVersion",
    "approve",
    "check_inputs",
    "corrections",
    "datetime",
    "digest",
    "edit",
    "execute",
    "pending",
    "reject",
    "run_or_stage",
    "stage",
]
