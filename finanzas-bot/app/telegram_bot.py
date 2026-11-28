"""Bot de Telegram (long polling): no necesita servidor público, dominio ni HTTPS.

    python -m app.telegram_bot

Reutiliza toda la lógica del bot (parser, servicios, respuestas); acá solo se
traducen los mensajes de/hacia Telegram.
"""
from __future__ import annotations

import html
import logging
import re
import time

import httpx

from .config import settings
from .db import init_db, session_scope
from .handlers import Reply, handle_message

log = logging.getLogger("finanzas.telegram")

COMMANDS = [
    ("saldo", "💰 Saldos de tus cuentas"),
    ("resumen", "📊 Resumen del mes"),
    ("movimientos", "🧾 Últimos movimientos"),
    ("presupuestos", "🎯 Estado de presupuestos"),
    ("cuentas", "🏦 Tus cuentas"),
    ("exportar", "📤 Planilla CSV del mes"),
    ("deshacer", "↩️ Borrar el último movimiento"),
    ("ejemplos", "💡 Ejemplos de uso"),
    ("ayuda", "📋 Todos los comandos"),
]
TEXT_LIMIT = 4096


def to_html(text: str) -> str:
    """Convierte el formato estilo WhatsApp (*negrita*, _cursiva_) a HTML de Telegram."""
    out = html.escape(text, quote=False)
    out = re.sub(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])", r"<b>\1</b>", out)
    out = re.sub(r"(?<![\w_])_([^_\n]+?)_(?![\w_])", r"<i>\1</i>", out)
    return out


def command_to_text(text: str) -> str:
    """'/saldo@MiBot banco' -> 'saldo banco'; '/start' -> 'hola'."""
    m = re.match(r"^/(\w+)(?:@\w+)?\s*(.*)$", text.strip(), re.S)
    if not m:
        return text
    cmd, rest = m.group(1).lower(), m.group(2)
    if cmd in ("start", "inicio"):
        return "hola"
    return f"{cmd} {rest}".strip()


def keyboard(buttons: list[tuple[str, str]]) -> dict:
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    return {"inline_keyboard": [[{"text": t, "callback_data": bid[:64]} for bid, t in row] for row in rows]}


def _chunks(text: str) -> list[str]:
    if len(text) <= TEXT_LIMIT:
        return [text]
    parts, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > TEXT_LIMIT and cur:
            parts.append(cur)
            cur = ""
        cur += ("\n" if cur else "") + line
    return parts + ([cur] if cur else [])


class TelegramBot:
    def __init__(self, token: str | None = None, http: httpx.Client | None = None,
                 allowed_ids: list[str] | None = None):
        self.token = token or settings.telegram_token
        if not self.token:
            raise SystemExit("Falta TELEGRAM_TOKEN en el .env (te lo da @BotFather).")
        self.base = f"https://api.telegram.org/bot{self.token}"
        self.http = http or httpx.Client(timeout=70)
        self.allowed = allowed_ids if allowed_ids is not None else settings.telegram_allowed_ids
        self.offset = 0

    # ------------------------------------------------------------ API
    def call(self, method: str, **params) -> dict:
        files = params.pop("_files", None)
        if files:
            resp = self.http.post(f"{self.base}/{method}", data=params, files=files)
        else:
            resp = self.http.post(f"{self.base}/{method}", json=params)
        data = resp.json()
        if not data.get("ok"):
            log.error("Telegram %s falló: %s", method, data)
        return data

    def send_reply(self, chat_id: int, reply: Reply) -> None:
        chunks = _chunks(reply.text)
        for i, chunk in enumerate(chunks):
            params = {"chat_id": chat_id, "text": to_html(chunk), "parse_mode": "HTML",
                      "disable_web_page_preview": True}
            if reply.buttons and i == len(chunks) - 1:
                params["reply_markup"] = keyboard(reply.buttons)
            result = self.call("sendMessage", **params)
            if not result.get("ok"):  # si el HTML falla por algún carácter raro, va en texto plano
                params.pop("parse_mode")
                params["text"] = chunk
                self.call("sendMessage", **params)
        if reply.document:
            d = reply.document
            self.call("sendDocument", chat_id=str(chat_id), caption=d.caption,
                      _files={"document": (d.filename, d.content, d.mime_type)})

    # ------------------------------------------------------------ lógica
    def is_allowed(self, user_id: int) -> bool:
        return not self.allowed or str(user_id) in self.allowed

    def handle_update(self, update: dict) -> list[Reply]:
        if "callback_query" in update:
            cq = update["callback_query"]
            self.call("answerCallbackQuery", callback_query_id=cq["id"])
            user, chat_id, text = cq["from"], cq["message"]["chat"]["id"], cq.get("data", "")
        elif "message" in update:
            msg = update["message"]
            user, chat_id = msg.get("from", {}), msg["chat"]["id"]
            text = msg.get("text")
            if text is None:
                self.send_reply(chat_id, Reply("📝 Por ahora solo entiendo mensajes de texto. Escribí /ayuda."))
                return []
        else:
            return []

        if not self.is_allowed(user.get("id")):
            log.warning("Usuario no autorizado: %s", user.get("id"))
            self.send_reply(chat_id, Reply(
                f"🔒 Este bot es privado.\nTu ID de Telegram es *{user.get('id')}*: si sos el dueño, "
                "agregalo en TELEGRAM_ALLOWED_IDS."))
            return []

        self.call("sendChatAction", chat_id=chat_id, action="typing")
        name = " ".join(filter(None, [user.get("first_name"), user.get("last_name")])) or None
        try:
            with session_scope() as s:
                replies = handle_message(s, f"tg:{user['id']}", command_to_text(text), name)
        except Exception:  # noqa: BLE001
            log.exception("Error procesando update %s", update.get("update_id"))
            replies = [Reply("😵 Tuve un problema procesando tu mensaje. Probá de nuevo.")]
        for r in replies:
            self.send_reply(chat_id, r)
        return replies

    def run(self) -> None:
        init_db()
        me = self.call("getMe")
        if not me.get("ok"):
            raise SystemExit("Token de Telegram inválido. Revisá TELEGRAM_TOKEN.")
        self.call("deleteWebhook")
        self.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS])
        log.info("🤖 Bot @%s funcionando. Ctrl+C para detener.", me["result"]["username"])
        if not self.allowed:
            log.warning("TELEGRAM_ALLOWED_IDS vacío: cualquiera que encuentre el bot puede usarlo.")
        while True:
            try:
                data = self.call("getUpdates", offset=self.offset, timeout=50,
                                 allowed_updates=["message", "callback_query"])
                for update in data.get("result", []):
                    self.offset = update["update_id"] + 1
                    self.handle_update(update)
            except KeyboardInterrupt:
                log.info("Bot detenido.")
                return
            except Exception:  # noqa: BLE001 - cortes de red, etc.
                log.exception("Error en el loop; reintento en 5 s")
                time.sleep(5)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no loguear URLs con el token
    TelegramBot().run()


if __name__ == "__main__":
    main()
