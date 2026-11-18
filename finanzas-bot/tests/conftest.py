import os

os.environ["DATABASE_URL"] = "sqlite://"  # en memoria
os.environ.setdefault("WHATSAPP_APP_SECRET", "")

import pytest  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

from app import db  # noqa: E402


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    db.init_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    s = factory()
    yield s
    s.close()


@pytest.fixture()
def chat(session):
    """Envía un mensaje y devuelve el texto de la última respuesta."""
    from app.handlers import handle_message

    def _send(text: str, phone: str = "5491100000000") -> str:
        replies = handle_message(session, phone, text, "Ana Test")
        session.commit()
        return replies[-1].text

    return _send
