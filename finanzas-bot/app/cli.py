"""Simulador por consola: probá el bot sin WhatsApp.

    python -m app.cli               # modo interactivo
    python -m app.cli "gasté 500 café"   # un solo mensaje
"""
from __future__ import annotations

import sys
from pathlib import Path

from .db import init_db, session_scope
from .handlers import handle_message

PHONE = "5490000000000"


def _print(replies) -> None:
    for r in replies:
        print("\n" + r.text)
        if r.buttons:
            print("   " + "  ".join(f"[{title}]" for _, title in r.buttons))
        if r.document:
            path = Path(r.document.filename)
            path.write_bytes(r.document.content)
            print(f"   📎 Archivo guardado en {path.resolve()}")
    print()


def main() -> None:
    init_db()
    if len(sys.argv) > 1:
        with session_scope() as s:
            _print(handle_message(s, PHONE, " ".join(sys.argv[1:]), "Usuario"))
        return
    print("💬 Simulador del bot de finanzas. Escribí 'salir' para terminar.\n")
    while True:
        try:
            text = input("vos › ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"salir", "exit", "quit"}:
            break
        if text:
            with session_scope() as s:
                _print(handle_message(s, PHONE, text, "Usuario"))


if __name__ == "__main__":
    main()
