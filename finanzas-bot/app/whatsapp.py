"""Cliente de la WhatsApp Cloud API (Meta) y utilidades del webhook."""
from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass

import httpx

from .config import settings
from .handlers import Reply

log = logging.getLogger("finanzas.whatsapp")

TEXT_LIMIT = 4096
INTERACTIVE_BODY_LIMIT = 1024
BUTTON_TITLE_LIMIT = 20


@dataclass
class IncomingMessage:
    id: str
    phone: str
    name: str | None
    type: str
    text: str | None  # texto o id del botón presionado


def verify_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    """Valida la cabecera X-Hub-Signature-256 que firma Meta con el App Secret."""
    if not app_secret:
        return True  # sin secreto configurado no se valida (solo para desarrollo)
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def parse_webhook(payload: dict) -> list[IncomingMessage]:
    messages: list[IncomingMessage] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for msg in value.get("messages", []):
                mtype = msg.get("type")
                text = None
                if mtype == "text":
                    text = msg.get("text", {}).get("body")
                elif mtype == "interactive":
                    inter = msg.get("interactive", {})
                    reply = inter.get("button_reply") or inter.get("list_reply") or {}
                    text = reply.get("id")
                elif mtype == "button":  # botones de plantillas
                    text = msg.get("button", {}).get("payload") or msg.get("button", {}).get("text")
                messages.append(IncomingMessage(
                    id=msg.get("id", ""), phone=msg.get("from", ""),
                    name=names.get(msg.get("from")), type=mtype or "unknown", text=text,
                ))
    return messages


def _recipient(phone: str) -> str:
    if settings.fix_argentina_numbers and phone.startswith("549") and len(phone) == 13:
        return "54" + phone[3:]
    return phone


def _split(text: str, limit: int = TEXT_LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > limit and current:
            parts.append(current)
            current = ""
        current += ("\n" if current else "") + line
    if current:
        parts.append(current)
    return parts


class WhatsAppClient:
    def __init__(self, token: str | None = None, phone_number_id: str | None = None,
                 version: str | None = None, http: httpx.AsyncClient | None = None):
        self.token = token or settings.whatsapp_token
        self.phone_number_id = phone_number_id or settings.whatsapp_phone_number_id
        self.base = f"https://graph.facebook.com/{version or settings.graph_api_version}/{self.phone_number_id}"
        self.http = http or httpx.AsyncClient(timeout=20)

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    async def _post_message(self, body: dict) -> dict:
        body = {"messaging_product": "whatsapp", **body}
        resp = await self.http.post(f"{self.base}/messages", json=body, headers=self._headers)
        if resp.status_code >= 400:
            log.error("Error de WhatsApp API (%s): %s", resp.status_code, resp.text)
        resp.raise_for_status()
        return resp.json()

    async def mark_read(self, message_id: str) -> None:
        try:
            await self._post_message({"status": "read", "message_id": message_id})
        except httpx.HTTPError:
            log.warning("No se pudo marcar como leído %s", message_id)

    async def send_text(self, to: str, text: str) -> None:
        for chunk in _split(text):
            await self._post_message({
                "recipient_type": "individual", "to": _recipient(to), "type": "text",
                "text": {"body": chunk, "preview_url": False},
            })

    async def send_buttons(self, to: str, text: str, buttons: list[tuple[str, str]]) -> None:
        await self._post_message({
            "recipient_type": "individual", "to": _recipient(to), "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": text},
                "action": {"buttons": [
                    {"type": "reply", "reply": {"id": bid[:256], "title": title[:BUTTON_TITLE_LIMIT]}}
                    for bid, title in buttons[:3]
                ]},
            },
        })

    async def send_document(self, to: str, filename: str, content: bytes, mime: str, caption: str = "") -> None:
        resp = await self.http.post(
            f"{self.base}/media", headers=self._headers,
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": (filename, content, mime)},
        )
        resp.raise_for_status()
        media_id = resp.json()["id"]
        await self._post_message({
            "recipient_type": "individual", "to": _recipient(to), "type": "document",
            "document": {"id": media_id, "filename": filename, "caption": caption},
        })

    async def send_reply(self, to: str, reply: Reply) -> None:
        if reply.buttons and len(reply.text) <= INTERACTIVE_BODY_LIMIT:
            await self.send_buttons(to, reply.text, reply.buttons)
        elif reply.buttons:
            # Texto largo: va como texto común y los botones en un mensaje corto aparte
            await self.send_text(to, reply.text)
            await self.send_buttons(to, "¿Algo más?", reply.buttons)
        else:
            await self.send_text(to, reply.text)
        if reply.document:
            d = reply.document
            await self.send_document(to, d.filename, d.content, d.mime_type, d.caption)
