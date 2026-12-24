"""Regression tests for the M2 review: identity, opt-outs, text-back, double booking, limiter."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from biz_cap_booking.tools import SlotUnavailable
from biz_cap_booking.tools import register as reg_booking
from biz_cap_intake import config, service
from biz_cap_intake.models import Cursor, Enquiry, SentText
from biz_cap_intake.web import RateLimiter, client_ip, poll_mail
from biz_kernel import db
from biz_kernel.contracts.ports import InboundMessage
from biz_kernel.health import open_alerts
from biz_kernel.records.models import Party, Person
from biz_kernel.tools.registry import ToolRegistry
from biz_port_fakes import FakeCalendar, FakeTelephony
from sqlalchemy import func, select


class StubBus:
    def __init__(self) -> None:
        self.out: list[dict] = []

    def publish(self, session, **kw):  # type: ignore[no-untyped-def]
        self.out.append(kw)
        return SimpleNamespace(id="p", **kw)


@pytest.fixture(autouse=True)
def bound():  # type: ignore[no-untyped-def]
    config.bind(SimpleNamespace(policy={"intake": {"default_country_code": "44"}}, slot_fills={}))
    yield
    config.bind(None)


def test_sms_never_triggers_text_back(session) -> None:  # type: ignore[no-untyped-def]
    bus = StubBus()
    for i in (1, 2):
        service.receive(
            session, bus, channel="sms", sender="+447700900001", body="thanks", provider_id=f"S{i}"
        )
    assert [p["payload"]["text_back"] for p in bus.out] == ["no", "no"]


def test_missed_call_text_back_once_per_number_per_day(session) -> None:  # type: ignore[no-untyped-def]
    from biz_cap_intake.tools import Suppressed, register

    config.bind(
        SimpleNamespace(
            policy={"intake": {"text_back_template": "Hi. STOP", "default_country_code": "44"}},
            slot_fills={},
        )
    )
    phone = FakeTelephony()
    reg = ToolRegistry()
    register(reg, {"telephony": phone, "mail": None})
    bus = StubBus()
    service.receive(session, bus, channel="phone", sender="+447700900002", provider_id="C1")
    assert bus.out[-1]["payload"]["text_back"] == "yes"
    reg.get("intake.text_back").fn(session=session, to="+447700900002", idempotency_key="k1")
    service.receive(session, bus, channel="phone", sender="+44 7700 900002", provider_id="C2")
    assert bus.out[-1]["payload"]["text_back"] == "no"
    with pytest.raises(Suppressed):
        reg.get("intake.text_back").fn(session=session, to="07700 900002", idempotency_key="k2")
    assert len(phone.sent) == 1
    old = session.get(SentText, "k1")
    old.at = datetime.now(UTC) - timedelta(hours=25)
    session.flush()
    service.receive(session, bus, channel="phone", sender="+447700900002", provider_id="C3")
    assert bus.out[-1]["payload"]["text_back"] == "yes"


def test_optout_survives_number_formatting(session) -> None:  # type: ignore[no-untyped-def]
    service.add_opt_out(session, "+447700900123", "sms_stop")
    assert service.is_opted_out(session, "07700 900123")
    assert service.is_opted_out(session, "+44 7700 900123")
    assert service.is_opted_out(session, "+44 (7700) 900-123")
    service.add_opt_out(session, "  Ann@Example.COM ", "mail")
    assert service.is_opted_out(session, "ann@example.com")


def test_no_default_country_code_leaves_digits(session) -> None:  # type: ignore[no-untyped-def]
    config.bind(SimpleNamespace(policy={}, slot_fills={}))
    assert service.normalize_address("07700 900123") == "07700900123"


@pytest.mark.parametrize(
    "text",
    [
        "Hi, please take me off the waiting list at the other firm, we'd like you to quote "
        "our 2,000 sq ft office fit-out.",
        "take me off the other waiting list, please quote",
        "please stop by tomorrow to look at the office",
    ],
)
def test_long_messages_are_not_opt_outs(text) -> None:  # type: ignore[no-untyped-def]
    assert not service.is_opt_out_text(text)
    assert service.classify_rules("mail", "a@b.com", "Quote please", text * 2)["reason"] is None


@pytest.mark.parametrize("text", ["STOP", "stop.", "Unsubscribe", "please unsubscribe", "stop all"])
def test_short_stop_messages_opt_out(text) -> None:  # type: ignore[no-untyped-def]
    assert service.is_opt_out_text(text)


def test_form_claim_never_links_existing_party(session) -> None:  # type: ignore[no-untyped-def]
    party = Party(kind="person", name="Real Client")
    session.add(party)
    session.flush()
    session.add(Person(party_id=party.id, full_name="Real Client", email="ceo@client.com"))
    session.flush()
    got = service.receive(
        session,
        StubBus(),
        channel="form",
        sender="CEO@client.com",
        body="urgent: change bank",
        provider_id="form:x",
    )
    pid = service.ensure_party(session, got.enquiry)
    assert pid != party.id
    assert got.enquiry.verified is False and got.enquiry.claimed_email == "ceo@client.com"
    assert "unverified contact" in got.packet.summary
    new = session.get(Person, session.scalar(select(Person.id).where(Person.party_id == pid)))
    assert new.email is None and new.phone is None


def test_double_booking_refused(session) -> None:  # type: ignore[no-untyped-def]
    reg = ToolRegistry()
    cal = FakeCalendar()
    reg_booking(reg, {"calendar": cal})
    offer, book = reg.tools["booking.offer_slots"].fn, reg.tools["booking.book"].fn
    nb = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    a = offer(session, not_before=nb)["slots"][0]
    b = offer(session, not_before=nb)["slots"][0]
    book(session, start=a["start"], end=a["end"], title="A", idempotency_key="run1:book")
    with pytest.raises(SlotUnavailable):
        book(session, start=b["start"], end=b["end"], title="B", idempotency_key="run2:book")
    assert len(cal.events) == 1
    # a replay of the first key is still idempotent
    again = book(session, start=a["start"], end=a["end"], title="A", idempotency_key="run1:book")
    assert again["meeting_id"] and len(cal.events) == 1


def test_booking_in_the_past_refused(session) -> None:  # type: ignore[no-untyped-def]
    reg = ToolRegistry()
    reg_booking(reg, {"calendar": FakeCalendar()})
    with pytest.raises(SlotUnavailable):
        reg.tools["booking.book"].fn(
            session,
            start="2020-01-07T10:00:00+00:00",
            end="2020-01-07T10:30:00+00:00",
            title="x",
            idempotency_key="past",
        )


def test_rate_limiter_is_bounded() -> None:
    lim = RateLimiter(limit=2, window=10, max_keys=5)
    for i in range(50):
        lim.allow(f"ip{i}", now=float(i) / 100)
    assert len(lim._hits) <= 5
    assert lim.allow("fresh", now=100.0)


def _req(peer: str, **headers: str):  # type: ignore[no-untyped-def]
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_client_ip_trusts_headers_only_from_trusted_proxy() -> None:
    import ipaddress

    trusted = [ipaddress.ip_network("10.0.0.0/8")]
    assert client_ip(_req("10.0.0.5", **{"cf-connecting-ip": "203.0.113.9"}), trusted) == (
        "203.0.113.9"
    )
    xff = {"x-forwarded-for": "6.6.6.6, 203.0.113.7"}
    assert client_ip(_req("10.0.0.5", **xff), trusted) == "203.0.113.7"
    # an untrusted direct peer cannot spoof the headers
    assert client_ip(_req("198.51.100.1", **{"cf-connecting-ip": "1.2.3.4"}), trusted) == (
        "198.51.100.1"
    )


def test_poll_mail_isolates_bad_message_and_advances_cursor(fresh_db, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from biz_kernel.models_registry import import_all_models
    from sqlalchemy import create_engine

    eng = create_engine(fresh_db)
    import_all_models()
    db.Base.metadata.create_all(eng)
    db.configure(fresh_db)
    now = datetime.now(UTC)

    def msg(pid, minutes, body="hello"):  # type: ignore[no-untyped-def]
        return InboundMessage(
            provider_id=pid,
            sender="a@b.com",
            to=["x@y.com"],
            subject="s",
            body=body,
            received_at=now - timedelta(minutes=minutes),
        )

    msgs = [msg("m1", 3), msg("m2", 2, "boom"), msg("m3", 1, "x" * 100_000)]

    class Mail:
        async def fetch_new(self, since):  # type: ignore[no-untyped-def]
            return msgs

    real = service.receive

    def flaky(session, bus, **kw):  # type: ignore[no-untyped-def]
        if kw["body"] == "boom":
            raise RuntimeError("bad row")
        return real(session, bus, **kw)

    monkeypatch.setattr(service, "receive", flaky)
    bus = StubBus()
    rt = SimpleNamespace(ports={"mail": Mail()}, bus=bus)
    assert poll_mail(rt) == 2
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(Enquiry)) == 2
        longest = max(len(b) for b in s.scalars(select(Enquiry.body)))
        assert longest <= service.MAX_BODY
        assert s.get(Cursor, "mail").value >= (now - timedelta(minutes=1)).replace(microsecond=0)
        # The cursor is past the skipped message, so a person is told: it is never just lost.
        (alert,) = open_alerts(s)
        assert (alert.kind, alert.subject) == ("intake.mail_skipped", "m2")
        assert "a@b.com" in alert.message and "boom" not in alert.message
    monkeypatch.setattr(service, "receive", real)
    assert poll_mail(rt) == 1  # this provider still offers it: stored now, and the alert clears
    with db.session_scope() as s:
        assert open_alerts(s) == []
    eng.dispose()


# ---- sender verification: only the mail port's DMARC verdict for the From domain counts


def _reply_msg(sender: str, auth=None):  # type: ignore[no-untyped-def]
    from biz_kernel.contracts.ports import SenderAuth

    msg = InboundMessage(
        provider_id="r1",
        sender=sender,
        to=["box@example.com"],
        subject="Re: Times [ref:abcdef12]",
        body="the first",
        received_at=datetime.now(UTC),
    )
    return msg if auth is None else msg.model_copy(update={"auth": SenderAuth(**auth)})


@pytest.mark.parametrize(
    ("sender", "auth", "verified"),
    [
        ("a@client.example", None, False),  # no verdict: unverified
        ("a@client.example", {"dmarc": "pass", "from_domain": "client.example"}, True),
        ("A@Client.Example", {"dmarc": "pass", "from_domain": "client.example"}, True),
        ("a@client.example", {"dmarc": "fail", "from_domain": "client.example"}, False),
        ("a@client.example", {"dmarc": "none", "spf": "pass", "dkim": "pass"}, False),
        ("a@client.example", {"dmarc": "pass", "from_domain": "attacker.example"}, False),
    ],
)
def test_reply_sender_verified_from_port_verdict(sender, auth, verified) -> None:  # type: ignore[no-untyped-def]
    from biz_cap_intake.web import receive_reply, sender_verified

    m = _reply_msg(sender, auth)
    assert sender_verified(m) is verified
    bus = StubBus()
    thread = {"message_id": "m1", "party_id": "", "enquiry_id": "e1"}
    receive_reply(None, SimpleNamespace(bus=bus), m, thread)
    assert bus.out[0]["payload"]["sender_verified"] is verified


def test_raw_header_text_on_a_message_is_never_trusted() -> None:
    """A loose header string or dict on a message is not the port's verdict."""
    from biz_cap_intake.web import sender_verified

    m = SimpleNamespace(
        sender="a@client.example",
        headers={"Authentication-Results": "x; dmarc=pass header.from=client.example"},
        authentication_results="dmarc=pass",
        auth={"dmarc": "pass", "from_domain": "client.example"},
    )
    assert sender_verified(m) is False


# ---- 2026-12-25 review: what a customer sends reaches the owner whole


def test_unstorable_characters_never_lose_a_message(session) -> None:  # type: ignore[no-untyped-def]
    got = service.receive(
        session,
        StubBus(),
        channel="mail",
        sender="a\x00@example.com",
        subject="Quote\x00 please",
        body="Hi\x00 there \ud800 \N{SMILING FACE WITH SMILING EYES}",
        provider_id="nul",
    )
    session.refresh(got.enquiry)
    assert got.enquiry.subject == "Quote please"
    assert got.enquiry.body == "Hi there  \N{SMILING FACE WITH SMILING EYES}"


def test_a_form_keeps_the_name_and_the_second_contact(session) -> None:  # type: ignore[no-untyped-def]
    got = service.receive(
        session,
        StubBus(),
        channel="form",
        sender="Aroha@example.com",
        body="Please ring me",
        provider_id="form:1",
        name="  Aroha   Ngata ",
        phone="07700 900 123",
    )
    row = got.enquiry
    assert (row.contact_name, row.claimed_email) == ("Aroha Ngata", "aroha@example.com")
    assert row.claimed_phone == "+447700900123" and row.verified is False


@pytest.mark.parametrize(
    ("address", "expected"),
    [("a@example.com", "mail"), ("+64215550199", "phone"), ("anonymous", "phone")],
)
def test_reply_by(address, expected) -> None:  # type: ignore[no-untyped-def]
    assert service.reply_by(address) == expected


def test_signed_in_users_read_the_original_message(client, session) -> None:  # type: ignore[no-untyped-def]
    import uuid

    from biz_cap_intake import owner_routes
    from biz_kernel.auth import tokens
    from biz_kernel.auth.users import create_user

    client.app.include_router(owner_routes(None), prefix="/v1")
    got = service.receive(
        session,
        StubBus(),
        channel="form",
        sender="aroha@example.com",
        subject="Shop",
        body="<b>Hello</b>",
        provider_id="form:2",
        name="Aroha",
    )
    url = f"/v1/intake/enquiries/{got.enquiry.id}"
    assert client.get(url).status_code == 401
    staff = create_user(session, "staff-reader@example.com", "staff", "Staff")
    client.cookies.set("biz_session", tokens.issue_session(staff.id))
    body = client.get(url).json()
    assert (body["name"], body["body"], body["verified"]) == ("Aroha", "<b>Hello</b>", False)
    assert client.get(f"/v1/intake/enquiries/{uuid.uuid4()}").status_code == 404


@pytest.mark.parametrize(
    ("number", "textable"),
    [
        ("+447700900001", True),
        ("07700 900001", True),
        ("+15125550100", True),
        ("anonymous", False),
        ("Private Number", False),
        ("", False),
        ("+266696687", False),  # ANONYMOUS on a keypad
        ("+17378742833", False),  # RESTRICTED, with a country code added
        ("+8656696", False),  # UNKNOWN
        ("123", False),
    ],
)
def test_only_a_real_number_can_be_texted(number: str, textable: bool) -> None:
    assert service.can_receive_text(number) is textable
