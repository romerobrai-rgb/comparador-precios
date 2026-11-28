import pytest

from app import telegram_bot as tg


def test_to_html():
    assert tg.to_html("*Hola* _vos_ <x> 5 * 3") == "<b>Hola</b> <i>vos</i> &lt;x&gt; 5 * 3"


@pytest.mark.parametrize("text,expected", [
    ("/start", "hola"), ("/saldo", "saldo"), ("/saldo@MiBot banco", "saldo banco"),
    ("gasté 500", "gasté 500"),
])
def test_commands(text, expected):
    assert tg.command_to_text(text) == expected


class FakeHTTP:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None, data=None, files=None):
        self.calls.append((url.rsplit("/", 1)[-1], json or data))

        class R:
            def json(self_inner):
                return {"ok": True, "result": []}
        return R()


@pytest.fixture()
def bot(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app import db

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    db.init_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(tg, "session_scope", lambda: db.session_scope(factory))
    http = FakeHTTP()
    return tg.TelegramBot(token="x", http=http, allowed_ids=["42"]), http


def _msg(text, uid=42):
    return {"update_id": 1, "message": {"chat": {"id": uid}, "from": {"id": uid, "first_name": "Ana"}, "text": text}}


def test_message_flow(bot):
    b, http = bot
    b.handle_update(_msg("/start"))
    replies = b.handle_update(_msg("gasté 1.500 en el super"))
    assert "Gasto registrado" in replies[-1].text
    sent = [p for m, p in http.calls if m == "sendMessage"]
    assert sent[-1]["parse_mode"] == "HTML" and "<b>" in sent[-1]["text"]
    assert sent[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "deshacer"


def test_button_press(bot):
    b, http = bot
    b.handle_update(_msg("/start"))
    b.handle_update(_msg("1000 cafe"))
    cq = {"update_id": 2, "callback_query": {"id": "c1", "data": "deshacer", "from": {"id": 42},
                                             "message": {"chat": {"id": 42}}}}
    assert "Eliminado" in b.handle_update(cq)[-1].text
    assert any(m == "answerCallbackQuery" for m, _ in http.calls)


def test_unauthorized_user_gets_their_id(bot):
    b, http = bot
    assert b.handle_update(_msg("hola", uid=7)) == []
    assert "7" in [p for m, p in http.calls if m == "sendMessage"][-1]["text"]


def test_export_sends_document(bot):
    b, http = bot
    b.handle_update(_msg("/start"))
    b.handle_update(_msg("1000 cafe"))
    b.handle_update(_msg("/exportar"))
    assert any(m == "sendDocument" for m, _ in http.calls)
