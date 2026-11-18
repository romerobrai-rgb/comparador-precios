import hashlib
import hmac
import json

import pytest

from app import whatsapp
from app.whatsapp import parse_webhook, verify_signature


def _payload(text="1500 cafe", mid="wamid.1", interactive=False):
    msg = {"from": "5491112345678", "id": mid, "timestamp": "0"}
    if interactive:
        msg |= {"type": "interactive", "interactive": {"type": "button_reply",
                "button_reply": {"id": "saldo", "title": "💰 Saldos"}}}
    else:
        msg |= {"type": "text", "text": {"body": text}}
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": "5491112345678", "profile": {"name": "Ana"}}],
        "messages": [msg]}}]}]}


def test_parse_text_and_button():
    [m] = parse_webhook(_payload())
    assert (m.phone, m.text, m.name) == ("5491112345678", "1500 cafe", "Ana")
    [b] = parse_webhook(_payload(interactive=True))
    assert b.text == "saldo"


def test_status_updates_are_ignored():
    payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "x"}]}}]}]}
    assert parse_webhook(payload) == []


def test_signature():
    body = b'{"a":1}'
    sig = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    assert verify_signature(body, sig, "secret")
    assert not verify_signature(body, "sha256=bad", "secret")
    assert not verify_signature(body, None, "secret")


def test_split_long_text():
    parts = whatsapp._split("\n".join(["x" * 100] * 100), limit=1000)
    assert all(len(p) <= 1000 for p in parts) and len(parts) > 1


class FakeClient:
    def __init__(self):
        self.sent = []

    async def mark_read(self, _):
        pass

    async def send_reply(self, to, reply):
        self.sent.append((to, reply))


@pytest.fixture()
def api(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app import db, main

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    db.init_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setattr(main, "session_scope", lambda: db.session_scope(factory))
    fake = FakeClient()
    monkeypatch.setattr(main, "get_client", lambda: fake)
    return main, fake


def test_webhook_end_to_end(api):
    from fastapi.testclient import TestClient

    main, fake = api
    with TestClient(main.app) as client:
        r = client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "cambiame",
                                           "hub.challenge": "42"})
        assert r.status_code == 200 and r.text == "42"
        assert client.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x"}).status_code == 403

        body = json.dumps(_payload("gasté 1500 en café")).encode()
        assert client.post("/webhook", content=body).status_code == 200
        # Reintento de Meta con el mismo id: no se duplica
        assert client.post("/webhook", content=body).status_code == 200
    texts = [r.text for _, r in fake.sent]
    assert any("Gasto registrado" in t for t in texts)
    assert sum("Gasto registrado" in t for t in texts) == 1


def test_unauthorized_number_is_ignored(api, monkeypatch):
    import asyncio

    main, fake = api
    import dataclasses

    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, allowed_numbers=["999"]))
    [m] = parse_webhook(_payload(mid="wamid.x"))
    assert asyncio.run(main.process_message(m, fake)) == []
