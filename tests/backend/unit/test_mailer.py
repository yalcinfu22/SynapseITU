import asyncio
import smtplib
import ssl
from threading import Event, get_ident
from unittest.mock import Mock

import pytest

from app.mailer import MailDeliveryError, SmtpConfig, SmtpMailer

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
            "quit",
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
    with pytest.raises(MailDeliveryError) as e:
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
        with pytest.raises(MailDeliveryError):
            await asyncio.wait_for(mailer.send(TO, "Test", "text"), 1)
    finally:
        release.set()
    conn.send_message.assert_called_once()
