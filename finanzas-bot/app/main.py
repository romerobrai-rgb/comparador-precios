"""API web: webhook de WhatsApp Cloud API."""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import SessionLocal, init_db, session_scope
from .handlers import Reply, handle_message
from .models import ProcessedMessage
from .whatsapp import IncomingMessage, WhatsAppClient, parse_webhook, verify_signature

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("finanzas")

_client: WhatsAppClient | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if not settings.whatsapp_app_secret:
        log.warning("WHATSAPP_APP_SECRET no configurado: no se validan las firmas del webhook.")
    if not settings.whatsapp_token or not settings.whatsapp_phone_number_id:
        log.warning("Faltan WHATSAPP_TOKEN o WHATSAPP_PHONE_NUMBER_ID: el bot no podrá responder.")
    if not settings.allowed_numbers:
        log.warning("ALLOWED_NUMBERS vacío: cualquier número puede usar el bot.")
    yield


app = FastAPI(title="Bot de Finanzas por WhatsApp", version="1.0.0", lifespan=lifespan)


def get_client() -> WhatsAppClient:
    global _client
    if _client is None:
        _client = WhatsAppClient()
    return _client


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/webhook")
def verify(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
) -> Response:
    """Verificación inicial que hace Meta al configurar el webhook."""
    if mode == "subscribe" and token == settings.whatsapp_verify_token:
        return Response(content=challenge, media_type="text/plain")
    raise HTTPException(status_code=403, detail="Token de verificación inválido")


@app.post("/webhook")
async def receive(request: Request, background: BackgroundTasks) -> dict:
    raw = await request.body()
    if not verify_signature(raw, request.headers.get("X-Hub-Signature-256"), settings.whatsapp_app_secret):
        raise HTTPException(status_code=401, detail="Firma inválida")
    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="JSON inválido")
    for msg in parse_webhook(payload):
        background.add_task(process_message, msg)
    # Meta necesita un 200 rápido; el procesamiento sigue en segundo plano.
    return {"status": "received"}


def _is_allowed(phone: str) -> bool:
    return not settings.allowed_numbers or phone in settings.allowed_numbers


def _first_time(message_id: str) -> bool:
    session = SessionLocal()
    try:
        session.add(ProcessedMessage(id=message_id))
        session.commit()
        return True
    except IntegrityError:
        session.rollback()
        return False
    finally:
        session.close()


async def process_message(msg: IncomingMessage, client: WhatsAppClient | None = None) -> list[Reply]:
    client = client or get_client()
    if not msg.id or not _first_time(msg.id):
        return []
    if not _is_allowed(msg.phone):
        log.warning("Mensaje ignorado de número no autorizado: %s", msg.phone)
        return []
    await client.mark_read(msg.id)
    if not msg.text:
        replies = [Reply("📝 Por ahora solo entiendo mensajes de texto. Escribí *ayuda* para ver los comandos.")]
    else:
        try:
            with session_scope() as s:
                replies = handle_message(s, msg.phone, msg.text, msg.name)
        except Exception:  # noqa: BLE001 - nunca dejamos al usuario sin respuesta
            log.exception("Error procesando mensaje %s", msg.id)
            replies = [Reply("😵 Tuve un problema procesando tu mensaje. Probá de nuevo en un momento.")]
    for reply in replies:
        try:
            await client.send_reply(msg.phone, reply)
        except Exception:  # noqa: BLE001
            log.exception("Error enviando respuesta a %s", msg.phone)
    return replies
