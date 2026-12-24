"""Payables: bills match POs, post once at the stated amount, and bank details change only
by a verified call-back that the owner approves."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
import yaml
from biz_cap_payables import config
from biz_cap_payables.models import BankAccount
from biz_cap_payables.tools import register
from biz_kernel.approvals import autonomy, staged
from biz_kernel.audit.log import AuditEntry
from biz_kernel.policy.engine import PolicyEngine
from biz_kernel.records.models import Party, Person
from biz_kernel.tools.registry import ToolRegistry
from biz_kernel.tools.shadow import SHADOW_EVIDENCE, ExecutionMode
from biz_port_fakes import FakeAccounting
from sqlalchemy import select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def stack() -> Any:
    config.bind(None)
    reg = ToolRegistry()
    acct = FakeAccounting()
    register(reg, {"accounting": acct})
    return reg, acct


def _call(reg: ToolRegistry, session: Session, tool: str, **args: Any) -> Any:
    return reg.get(tool).fn(session=session, **args)


def _supplier(session: Session, phone: str | None = "+64 21 555 0100") -> str:
    party = Party(kind="organisation", name="Supplier Ltd")
    session.add(party)
    session.flush()
    session.add(Person(party_id=party.id, full_name="Sam", phone=phone))
    session.flush()
    return str(party.id)


def _po(
    reg: ToolRegistry, session: Session, supplier: str, number: str = "PO-1", total: Any = 1200
) -> str:
    po_id = str(uuid.uuid4())
    _call(
        reg,
        session,
        "payables.po_record",
        po_id=po_id,
        supplier_party_id=supplier,
        number=number,
        total=total,
        currency="NZD",
    )
    return po_id


def _bill(
    reg: ToolRegistry,
    session: Session,
    supplier: str,
    total: Any,
    number: str = "B-1",
    po: str | None = "PO-1",
) -> dict[str, Any]:
    args: dict[str, Any] = {
        "supplier_party_id": supplier,
        "number": number,
        "total": total,
        "currency": "NZD",
    }
    if po:
        args["po_number"] = po
    return _call(reg, session, "payables.bill_record", **args)  # type: ignore[no-any-return]


def test_bill_matches_its_po_and_posts_once(session: Session, stack: Any) -> None:
    reg, acct = stack
    sup = _supplier(session)
    po = _po(reg, session, sup)
    bill = _bill(reg, session, sup, "1200.00")
    out = _call(reg, session, "payables.bill_match", bill_id=bill["bill_id"])
    assert out["status"] == "matched" and out["po_id"] == po and out["signals"] == []
    with pytest.raises(ValueError, match="does not match"):
        _call(
            reg,
            session,
            "payables.bill_post",
            bill_id=bill["bill_id"],
            amount="1199",
            idempotency_key="k",
        )
    posted = _call(
        reg,
        session,
        "payables.bill_post",
        bill_id=bill["bill_id"],
        amount="1200",
        idempotency_key="k",
    )
    again = _call(
        reg,
        session,
        "payables.bill_post",
        bill_id=bill["bill_id"],
        amount="1200",
        idempotency_key="k",
    )
    assert posted["status"] == "posted" and again["replayed"] and len(acct.bills) == 1


def test_bills_past_the_po_total_are_a_mismatch(session: Session, stack: Any) -> None:
    reg, _ = stack
    sup = _supplier(session)
    _po(reg, session, sup)
    first = _bill(reg, session, sup, 1000, "B-1")
    assert (
        _call(reg, session, "payables.bill_match", bill_id=first["bill_id"])["status"] == "matched"
    )
    second = _bill(reg, session, sup, 300, "B-2")
    out = _call(reg, session, "payables.bill_match", bill_id=second["bill_id"])
    assert out["status"] == "mismatch" and out["signals"] == ["bill_mismatch"]
    assert "over the PO total" in out["problems"][0]
    with pytest.raises(ValueError, match="not matched"):
        _call(
            reg,
            session,
            "payables.bill_post",
            bill_id=second["bill_id"],
            amount=300,
            idempotency_key="k2",
        )


def test_unknown_po_and_ambiguous_total_are_mismatches(session: Session, stack: Any) -> None:
    reg, _ = stack
    sup = _supplier(session)
    _po(reg, session, sup, "PO-1", 500)
    _po(reg, session, sup, "PO-2", 500)
    unknown = _bill(reg, session, sup, 500, "B-1", po="PO-9")
    assert (
        _call(reg, session, "payables.bill_match", bill_id=unknown["bill_id"])["status"]
        == "mismatch"
    )
    ambiguous = _bill(reg, session, sup, 500, "B-2", po=None)
    assert (
        _call(reg, session, "payables.bill_match", bill_id=ambiguous["bill_id"])["status"]
        == "mismatch"
    )


def test_bank_change_needs_the_number_on_record(session: Session, stack: Any) -> None:
    reg, _ = stack
    sup = _supplier(session)
    req = _call(
        reg,
        session,
        "payables.bank_change_request",
        supplier_party_id=sup,
        account="12-3456-7890123-00",
        account_name="Supplier Ltd",
        source="email from accounts@supplier.example (phone in email: +64 9 999 9999)",
    )
    assert req["callback_phone"] == "+64 21 555 0100" and req["signals"] == [
        "bank_change_requested"
    ]
    assert req["account"].endswith("2300") and "1234567890" not in req["account"]
    with pytest.raises(ValueError, match="not the supplier's number"):
        _call(
            reg,
            session,
            "payables.bank_change_confirm",
            change_id=req["change_id"],
            called_number="+64 9 999 9999",
            verified_by="owner",
            idempotency_key="k",
        )
    assert session.get(BankAccount, uuid.UUID(sup)) is None
    out = _call(
        reg,
        session,
        "payables.bank_change_confirm",
        change_id=req["change_id"],
        called_number="+64215550100",
        verified_by="owner",
        idempotency_key="k",
    )
    assert out["status"] == "applied"
    acct = session.get(BankAccount, uuid.UUID(sup))
    assert acct is not None and acct.account == "123456789012300"


def test_no_phone_on_record_cannot_be_confirmed(session: Session, stack: Any) -> None:
    reg, _ = stack
    sup = _supplier(session, phone=None)
    req = _call(
        reg,
        session,
        "payables.bank_change_request",
        supplier_party_id=sup,
        account="123456789",
        account_name="S",
        source="email",
    )
    assert req["problems"]
    with pytest.raises(ValueError, match="no phone number"):
        _call(
            reg,
            session,
            "payables.bank_change_confirm",
            change_id=req["change_id"],
            called_number="",
            verified_by="owner",
            idempotency_key="k",
        )


def test_bank_change_confirm_needs_approval_even_at_level_4(session: Session, stack: Any) -> None:
    reg, _ = stack
    pol = PolicyEngine(
        {"autonomy": {"default": 4}, "limits": {"max_amount": {"default": 1000000}}}, reg
    )
    autonomy.set_level(session, "bookkeeper", "payables.bank_change_confirm", 4, "owner")
    sup = _supplier(session)
    req = _call(
        reg,
        session,
        "payables.bank_change_request",
        supplier_party_id=sup,
        account="123456789",
        account_name="S",
        source="email",
    )
    args = {
        "change_id": req["change_id"],
        "called_number": "+64215550100",
        "verified_by": "owner",
        "idempotency_key": "k",
    }
    op = staged.run_or_stage(session, reg, pol, "bookkeeper", "payables.bank_change_confirm", args)
    assert isinstance(op, staged.StagedOperation)
    assert session.get(BankAccount, uuid.UUID(sup)) is None


def test_no_role_pack_may_confirm_bank_changes() -> None:
    for role in (ROOT / "roles").glob("*/role.yaml"):
        tools = {t for topic in yaml.safe_load(role.read_text())["topics"] for t in topic["tools"]}
        assert "payables.bank_change_confirm" not in tools, role


def test_payment_run_only_includes_verified_suppliers(session: Session, stack: Any) -> None:
    reg, _ = stack
    verified, unverified = _supplier(session), _supplier(session)
    for sup in (verified, unverified):
        _po(reg, session, sup)
        bill = _bill(reg, session, sup, 1200)
        _call(reg, session, "payables.bill_match", bill_id=bill["bill_id"])
        _call(
            reg,
            session,
            "payables.bill_post",
            bill_id=bill["bill_id"],
            amount=1200,
            idempotency_key=f"k-{sup}",
        )
    req = _call(
        reg,
        session,
        "payables.bank_change_request",
        supplier_party_id=verified,
        account="123456789",
        account_name="S",
        source="onboarding form",
    )
    _call(
        reg,
        session,
        "payables.bank_change_confirm",
        change_id=req["change_id"],
        called_number="+64 21 555 0100",
        verified_by="owner",
        idempotency_key="kc",
    )
    run = _call(reg, session, "payables.prepare_run", currency="NZD")
    assert len(run["bill_ids"]) == 1 and run["total_minor"] == 120000
    assert len(run["skipped"]) == 1 and "not verified" in run["skipped"][0]["why"]
    assert _call(reg, session, "payables.prepare_run", currency="NZD")["bill_ids"] == []  # once


@pytest.mark.parametrize("shadow", [False, True], ids=["supervised", "shadow"])
def test_owner_bank_change_routes(session: Session, stack: Any, shadow: bool) -> None:
    from types import SimpleNamespace

    from biz_cap_payables import owner_routes
    from biz_kernel.api.app import create_app
    from biz_kernel.auth.deps import current_user, get_session
    from fastapi.testclient import TestClient

    reg, _ = stack
    rt = SimpleNamespace(registry=reg, policy=PolicyEngine({"autonomy": {"default": 4}}, reg))
    app = create_app()
    app.include_router(owner_routes(rt), prefix="/v1")
    app.dependency_overrides[get_session] = lambda: session
    client = TestClient(app)
    sup = _supplier(session)
    body = {
        "supplier_party_id": sup,
        "account": "123456789",
        "account_name": "S",
        "source": "email",
    }
    assert client.post("/v1/payables/bank_changes", json=body).status_code == 401
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(email="s@x.org", role="staff")
    assert client.post("/v1/payables/bank_changes", json=body).status_code == 403
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(email="o@x.org", role="owner")
    change = client.post("/v1/payables/bank_changes", json=body).json()
    base = f"/v1/payables/bank_changes/{change['change_id']}"
    bad = client.post(f"{base}/confirm", json={"called_number": "+64 9 999 9999"})
    assert bad.status_code == 422
    if shadow:
        reg.execution_mode = ExecutionMode.SHADOW
        shadowed = client.post(f"{base}/confirm", json={"called_number": change["callback_phone"]})
        assert shadowed.status_code == 403 and not staged.pending(session)
        reg.execution_mode = ExecutionMode.SUPERVISED  # seed an approval made before shadow
    staged_out = client.post(
        f"{base}/confirm", json={"called_number": change["callback_phone"]}
    ).json()
    assert staged_out["status"] == "pending"  # even at autonomy 4
    assert client.post(f"{base}/apply").status_code == 409  # not approved yet
    assert session.get(BankAccount, uuid.UUID(sup)) is None
    staged.approve(session, uuid.UUID(staged_out["op_id"]), "owner", 1)
    if shadow:
        reg.execution_mode = ExecutionMode.SHADOW
        assert client.post(f"{base}/apply").status_code == 403
        assert session.get(BankAccount, uuid.UUID(sup)) is None
        evidence = session.scalars(
            select(AuditEntry).where(AuditEntry.kind == SHADOW_EVIDENCE)
        ).all()
        assert len(evidence) == 2
        assert all(
            event.detail["references"]["change_id"] == change["change_id"] for event in evidence
        )
        return
    assert client.post(f"{base}/apply").json()["status"] == "applied"
    assert client.post(f"{base}/apply").json()["replayed"] is True
    assert session.get(BankAccount, uuid.UUID(sup)) is not None


def _details(reg: ToolRegistry, session: Session, tool: str, **inputs: Any) -> dict[str, str]:
    details = reg.get(tool).details
    assert details is not None
    return details(session, inputs)


def test_the_approver_of_a_bill_sees_who_and_how_much(session: Session, stack: Any) -> None:
    reg, _ = stack
    sup = _supplier(session)
    _po(reg, session, sup)
    bill = _bill(reg, session, sup, "1200.00")
    shown = _details(reg, session, "payables.bill_post", bill_id=bill["bill_id"], amount=1200)
    assert shown["Supplier"] == "Supplier Ltd" and shown["Purchase order"] == "PO-1"
    assert shown["Their invoice"] == bill["number"]
    assert shown["You will owe"].startswith(f"{bill['currency']} 1,200.00 including tax of")


def test_the_approver_of_a_bank_change_sees_both_accounts(session: Session, stack: Any) -> None:
    """Changing where money goes is the approval most worth reading, and it showed an id."""
    reg, _ = stack
    sup = _supplier(session)

    def ask(account: str) -> dict[str, str]:
        change = _call(
            reg,
            session,
            "payables.bank_change_request",
            supplier_party_id=sup,
            account=account,
            account_name="Supplier Ltd",
            source="email from accounts@supplier.example",
        )
        return {"change_id": change["change_id"], "called_number": change["callback_phone"]}

    first = ask("12-3456-7890123-00")
    shown = _details(reg, session, "payables.bank_change_confirm", **first)
    assert shown == {
        "Supplier": "Supplier Ltd",
        "New account": "Supplier Ltd, ***********2300",
        "Current account": "None yet",
        "How they asked": "email from accounts@supplier.example",
        "Number on record": "+64 21 555 0100",
    }
    _call(
        reg,
        session,
        "payables.bank_change_confirm",
        **first,
        verified_by="Owner",
        idempotency_key="b-1",
    )
    second = _details(reg, session, "payables.bank_change_confirm", **ask("98-7654-3210987-00"))
    assert second["Current account"].endswith("2300") and second["New account"].endswith("8700")
    with pytest.raises(LookupError):
        _details(reg, session, "payables.bank_change_confirm", change_id=str(uuid.uuid4()))
