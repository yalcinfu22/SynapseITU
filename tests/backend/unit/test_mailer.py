import asyncio
import smtplib
import ssl
from threading import BoundedSemaphore, Event, get_ident
from unittest.mock import Mock

import pytest

from app import mailer as smtp_adapter
from app.mailer import MailDeliveryError, MailNotSubmittedError, SmtpConfig, SmtpMailer

SENDER = "system@example.test"
TO = "private@example.test"


def config(security="starttls", **changes):
    values = dict(
        host="smtp.example.test",
        port=587,
        sender=SENDER,
        security=security,
        username="synthetic-user",
        password="synthetic-secret",
        timeout=2,
    )
    return SmtpConfig(**(values | changes))


@pytest.mark.parametrize("security", ["tls", "starttls", "mailpit"])
async def test_send_one_message_off_loop(monkeypatch, security):
    loop_thread = get_ident()
    connection = Mock()

    def connect(*args, **kwargs):
        assert get_ident() != loop_thread
        return connection

    factory = Mock(side_effect=connect)
    monkeypatch.setattr(smtplib, "SMTP_SSL" if security == "tls" else "SMTP", factory)
    cfg = (
        config(security)
        if security != "mailpit"
        else SmtpConfig("mailpit", 1025, SENDER, "mailpit")
    )
    await SmtpMailer(cfg).send(TO, "Institutional verification", "synthetic message")
    assert factory.call_count == 1 and factory.call_args.kwargs["timeout"] == cfg.timeout
    if security == "mailpit":
        connection.starttls.assert_not_called()
        connection.login.assert_not_called()
    else:
        context = (
            factory.call_args.kwargs if security == "tls" else connection.starttls.call_args.kwargs
        )["context"]
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        calls = [call[0] for call in connection.method_calls]
        assert calls == (["starttls"] if security == "starttls" else []) + [
            "login",
            "send_message",
            "close",
        ]
    message = connection.send_message.call_args.args[0]
    assert message.get_content().strip() == "synthetic message"
    assert connection.send_message.call_args.kwargs == {"from_addr": SENDER, "to_addrs": [TO]}


@pytest.mark.parametrize(
    "changes",
    [
        {"host": "mail.example", "security": "mailpit"},
        {"host": "mailpit", "port": 1025, "security": "mailpit"},
        {"security": "plain"},
        {"timeout": 0},
        {"timeout": float("nan")},
        {"port": True},
        {"password": None},
        {"sender": "a@example.test, b@example.test"},
    ],
)
def test_configuration_fails_closed(changes):
    with pytest.raises(ValueError):
        config(**changes)


async def test_tls_failure_stops_before_auth_and_hides_server_response(monkeypatch, caplog):
    client = Mock()
    client.starttls.side_effect = smtplib.SMTPNotSupportedError("synthetic-secret " + TO)
    factory = Mock(return_value=client)
    monkeypatch.setattr(smtplib, "SMTP", factory)
    with pytest.raises(MailNotSubmittedError) as e:
        await SmtpMailer(config()).send(TO, "Private subject", "Private body")
    assert e.value.__context__ is None and factory.call_count == 1
    assert all(
        x not in str(e.value) + caplog.text
        for x in (TO, "synthetic-secret", "Private subject", "Private body")
    )
    client.login.assert_not_called()
    client.send_message.assert_not_called()
    client.close.assert_called_once()


@pytest.mark.parametrize(
    ("to", "subject"),
    [
        ("a@example.test, b@example.test", "test"),
        (TO, "subject\r\nBcc: other@example.test"),
        ("Name <a@example.test>", "test"),
    ],
)
async def test_header_validation_precedes_network(monkeypatch, to, subject):
    connect = Mock()
    monkeypatch.setattr(smtplib, "SMTP", connect)
    with pytest.raises(ValueError):
        await SmtpMailer(config()).send(to, subject, "text")
    connect.assert_not_called()


async def test_total_wait_is_bounded_and_no_retry(monkeypatch):
    release = Event()
    conn = Mock()
    conn.send_message.side_effect = lambda *args, **kwargs: release.wait(2)
    monkeypatch.setattr(smtplib, "SMTP", Mock(return_value=conn))
    mailer = SmtpMailer(SmtpConfig("mailpit", 1025, SENDER, "mailpit", timeout=0.02))
    try:
        with pytest.raises(MailDeliveryError) as err:
            await asyncio.wait_for(mailer.send(TO, "Test", "text"), 1)
        assert type(err.value) is MailDeliveryError
    finally:
        release.set()
    conn.send_message.assert_called_once()


@pytest.mark.parametrize("phase", ["connect", "implicit_tls", "authenticate", "send", "close"])
async def test_submission_boundary(monkeypatch, caplog, phase):
    server_details = "synthetic-secret Private body " + TO
    client = Mock()
    factory = Mock(return_value=client)
    cfg = config("tls" if phase == "implicit_tls" else "starttls")
    monkeypatch.setattr(smtplib, "SMTP_SSL" if phase == "implicit_tls" else "SMTP", factory)
    if phase == "connect":
        factory.side_effect = ConnectionRefusedError(server_details)
    elif phase == "implicit_tls":
        factory.side_effect = ssl.SSLError(server_details)
    elif phase == "authenticate":
        client.login.side_effect = smtplib.SMTPAuthenticationError(535, server_details.encode())
    elif phase == "send":
        client.send_message.side_effect = smtplib.SMTPServerDisconnected(server_details)
    else:
        client.close.side_effect = OSError(server_details)

    smtp = SmtpMailer(cfg)
    if phase == "close":
        await smtp.send(TO, "Private subject", "Private body")
    else:
        expected = MailDeliveryError if phase == "send" else MailNotSubmittedError
        with pytest.raises(expected) as err:
            await smtp.send(TO, "Private subject", "Private body")
        assert type(err.value) is expected
        assert err.value.__context__ is None and err.value.__cause__ is None
        assert all(
            value not in str(err.value) + caplog.text
            for value in (TO, "synthetic-secret", "Private subject", "Private body")
        )
    assert client.send_message.call_count == int(phase in {"send", "close"})
    assert client.close.call_count == int(phase not in {"connect", "implicit_tls"})
    client.quit.assert_not_called()
    factory.assert_called_once()


async def test_capacity_exhaustion_never_connects(monkeypatch):
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(smtp_adapter, "_slots", slots)
    connect = Mock()
    monkeypatch.setattr(smtplib, "SMTP", connect)
    slots.acquire()
    try:
        with pytest.raises(MailNotSubmittedError, match="SMTP is busy"):
            await SmtpMailer(config()).send(TO, "Private subject", "Private body")
    finally:
        slots.release()
    connect.assert_not_called()
