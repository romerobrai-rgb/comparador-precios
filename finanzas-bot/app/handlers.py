"""Convierte intenciones en respuestas para el usuario."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy.orm import Session

from . import categories as cats
from . import services as sv
from .config import settings
from .formatting import bar, money, pct, short_date
from .models import ADJUST, EXPENSE, INCOME, TRANSFER, Transaction, User
from .parser import Intent, parse, parse_period


@dataclass
class Document:
    filename: str
    content: bytes
    mime_type: str = "text/csv"
    caption: str = ""


@dataclass
class Reply:
    text: str
    buttons: list[tuple[str, str]] = field(default_factory=list)  # (id, título ≤ 20)
    document: Document | None = None


BTN_UNDO = ("deshacer", "↩️ Deshacer")
BTN_BALANCE = ("saldo", "💰 Saldos")
BTN_SUMMARY = ("resumen", "📊 Resumen del mes")
BTN_MOVES = ("movimientos", "🧾 Movimientos")
BTN_EXAMPLES = ("ejemplos", "💡 Ejemplos")

HELP = """🤖 *Tu asistente de finanzas*

*Registrar*
💸 Gasto → _gasté 3.500 en el super_
💰 Ingreso → _cobré 850k sueldo en banco_
🔁 Transferencia → _transferir 20.000 de banco a efectivo_

*Consultar*
💰 *saldo* · saldos de todas tus cuentas
🧾 *movimientos* · últimos registros
📊 *resumen* · mes actual (o _resumen mes pasado_, _resumen semana_, _resumen octubre_)
📤 *exportar* · planilla CSV del mes

*Cuentas*
🏦 *cuentas* · ver tus cuentas
➕ _nueva cuenta Mercado Pago 25.000_
⚖️ _ajustar saldo banco 152.300_
⭐ _cuenta principal banco_

*Presupuestos*
🎯 _presupuesto comida 80.000_ · *presupuestos*

*Corregir*
↩️ *deshacer* · borra el último movimiento
🗑️ _borrar #12_ · 🏷️ _categoria #12 regalos_

Escribí *ejemplos* para ver más formas de cargar datos."""

EXAMPLES = """💡 *Ejemplos que entiendo*

• _1500 café_ (sin verbo = gasto)
• _-2.300 nafta con mp_
• _pagué 45.000 de alquiler con banco_
• _ayer gasté 12k en pedidosya_
• _el 15/11 compré zapatillas 89.999 con tarjeta_
• _2 lucas birra_
• _3500 regalo para mamá #regalos_ (categoría a mano)
• _+120.000 freelance_
• _me pagaron 300 usd en dólares_
• _pasar 100 de dólares a banco a 1.150_ (con cotización)

Montos: _1.500_, _1500,50_, _15k_, _2 lucas_, _1,2 palos_ ✅
Fechas: _hoy_, _ayer_, _anteayer_, _15/11_ ✅"""


def handle_message(s: Session, phone: str, text: str, name: str | None = None) -> list[Reply]:
    user, created = sv.get_or_create_user(s, phone, name)
    replies: list[Reply] = []
    if created:
        hello = f"¡Hola{', ' + name.split()[0] if name else ''}! 👋 "
        replies.append(Reply(
            hello + "Soy tu asistente de finanzas personales.\n\n"
            "Te creé la cuenta *Efectivo* para empezar. Podés sumar tus bancos y billeteras "
            "con _nueva cuenta Banco Galicia 150.000_ (el número es el saldo actual).\n\n"
            "Para registrar un gasto, simplemente escribime: _gasté 3.500 en el super_",
            buttons=[BTN_EXAMPLES, ("ayuda", "📋 Ver comandos")],
        ))
        intent = parse(text, sv.today_local())
        if intent.name in ("greeting", "help", "unknown"):
            return replies
    else:
        intent = parse(text, sv.today_local())
    try:
        replies.append(dispatch(s, user, intent))
    except sv.FinanceError as exc:
        replies.append(Reply(f"⚠️ {exc}"))
    return replies


def dispatch(s: Session, user: User, intent: Intent) -> Reply:  # noqa: C901 - router
    d = intent.data
    name = intent.name
    if name == "greeting":
        first = f" {user.name.split()[0]}" if user.name else ""
        return Reply(f"¡Hola{first}! 👋 ¿Qué registramos hoy?", buttons=[BTN_BALANCE, BTN_SUMMARY, ("ayuda", "📋 Comandos")])
    if name == "help":
        return Reply(HELP, buttons=[BTN_BALANCE, BTN_SUMMARY, BTN_EXAMPLES])
    if name == "examples":
        return Reply(EXAMPLES)
    if name == "error":
        return Reply(f"⚠️ {d['msg']}")
    if name == "unknown":
        return Reply(
            "🤔 No entendí ese mensaje.\n\nProbá con _gasté 2.000 en nafta_, *saldo* o *resumen*. "
            "Escribí *ayuda* para ver todo lo que puedo hacer.",
            buttons=[("ayuda", "📋 Ver comandos"), BTN_EXAMPLES],
        )

    if name in ("expense", "income"):
        return _movement(s, user, EXPENSE if name == "expense" else INCOME, d)
    if name == "transfer":
        tx = sv.transfer(s, user, d["amount"], d["from"], d["to"], d["rate"], d["date"])
        bals = sv.balances(s, user)
        dest_txt = ""
        if tx.dest_amount_cents != tx.amount_cents:
            dest_txt = f" → {money(tx.dest_amount_cents, tx.dest_account.currency)}"
        return Reply(
            f"🔁 *Transferencia registrada* · #{tx.id}\n"
            f"{money(tx.amount_cents, tx.account.currency)}{dest_txt}\n"
            f"*{tx.account.name}* → *{tx.dest_account.name}*\n\n"
            f"Saldo {tx.account.name}: {money(bals.get(tx.account_id, 0), tx.account.currency)}\n"
            f"Saldo {tx.dest_account.name}: {money(bals.get(tx.dest_account_id, 0), tx.dest_account.currency)}",
            buttons=[BTN_UNDO, BTN_BALANCE],
        )

    if name == "list_accounts" or (name == "balance" and not d.get("account")):
        return _balances(s, user)
    if name == "balance":
        acc = sv.find_account(s, user, d["account"])
        bal = sv.balances(s, user).get(acc.id, 0)
        return Reply(f"🏦 *{acc.name}*: {money(bal, acc.currency)}", buttons=[BTN_MOVES, BTN_BALANCE])
    if name == "create_account":
        acc = sv.create_account(s, user, d["name"], d["currency"], d["initial"])
        extra = f" con saldo inicial {money(d['initial'], acc.currency)}" if d["initial"] else ""
        return Reply(f"✅ Cuenta *{acc.name}* ({acc.currency}) creada{extra}.", buttons=[BTN_BALANCE])
    if name == "rename_account":
        old, acc = sv.rename_account(s, user, d["old"], d["new"])
        return Reply(f"✏️ La cuenta *{old}* ahora se llama *{acc.name}*.")
    if name == "archive_account":
        acc, bal = sv.archive_account(s, user, d["name"])
        warn = f"\nOjo: tenía un saldo de {money(bal, acc.currency)}." if bal else ""
        return Reply(f"🗄️ Cuenta *{acc.name}* archivada. Su historial se conserva.{warn}")
    if name == "set_default_account":
        acc = sv.set_default_account(s, user, d["name"])
        return Reply(f"⭐ *{acc.name}* es ahora tu cuenta principal. Los movimientos sin cuenta van ahí.")
    if name == "adjust_balance":
        acc, before, diff = sv.adjust_balance(s, user, d["account"], d["amount"])
        if not diff:
            return Reply(f"👌 *{acc.name}* ya tenía exactamente {money(before, acc.currency)}.")
        return Reply(
            f"⚖️ *Saldo de {acc.name} ajustado*\n"
            f"Antes: {money(before, acc.currency)}\nAhora: {money(d['amount'], acc.currency)}\n"
            f"Diferencia: {money(diff, acc.currency, signed=True)}",
            buttons=[BTN_UNDO],
        )

    if name == "list_transactions":
        return _transactions(s, user, d["limit"], d.get("account"))
    if name in ("undo", "delete_transaction"):
        tx = sv.delete_transaction(s, user, d.get("id"))
        return Reply(f"🗑️ Eliminado: {_tx_line(tx, sv.today_local())}", buttons=[BTN_BALANCE])
    if name == "recategorize":
        tx = sv.recategorize(s, user, d["id"], d["category"])
        return Reply(f"🏷️ #{tx.id} ahora está en {cats.emoji(tx.category)} *{tx.category}*.")

    if name == "summary":
        return _summary(s, user, d["period"], d.get("only_expenses", False))
    if name == "export":
        start, end, label = parse_period(d["period"], sv.today_local())
        content = sv.export_csv(s, user, start, end)
        filename = f"finanzas_{start:%Y-%m-%d}_{end - timedelta(days=1):%Y-%m-%d}.csv"
        return Reply(
            f"📤 Te paso la planilla de {label}.",
            document=Document(filename, content, caption=f"Movimientos de {label}"),
        )

    if name == "set_budget":
        b = sv.set_budget(s, user, d["category"], d["amount"])
        start, end = sv.month_bounds(sv.today_local())
        spent = sv.category_spent(s, user, b.category, start, end, settings.default_currency)
        return Reply(
            f"🎯 Presupuesto mensual de {cats.emoji(b.category)} *{b.category}*: "
            f"{money(b.amount_cents)}\nEste mes llevás {money(spent)} ({pct(spent, b.amount_cents)}).",
            buttons=[("presupuestos", "🎯 Presupuestos")],
        )
    if name == "delete_budget":
        cat = sv.delete_budget(s, user, d["category"])
        return Reply(f"🗑️ Presupuesto de *{cat}* eliminado.")
    if name == "list_budgets":
        return _budgets(s, user)
    if name == "list_categories":
        exp = "\n".join(f"{e} {n}" for n, (e, _) in cats.EXPENSE_CATEGORIES.items())
        inc = "\n".join(f"{e} {n}" for n, (e, _) in cats.INCOME_CATEGORIES.items())
        return Reply(
            f"🏷️ *Categorías de gasto*\n{exp}\n📦 {cats.OTHER_EXPENSE}\n\n"
            f"🏷️ *Categorías de ingreso*\n{inc}\n💰 {cats.OTHER_INCOME}\n\n"
            "Las detecto solas por palabras clave. Para forzar una, usá _#categoria_."
        )
    return Reply("🤔 No entendí. Escribí *ayuda*.")


# --------------------------------------------------------------------------- helpers

def _movement(s: Session, user: User, kind: str, d: dict) -> Reply:
    res = sv.register_movement(s, user, kind, d["amount"], d["text"], d["date"], d["currency"], d["category"])
    tx = res.tx
    cur = tx.account.currency
    icon, label = ("💸", "Gasto registrado") if kind == EXPENSE else ("💰", "Ingreso registrado")
    when = ""
    if tx.occurred_at.date() != sv.today_local():
        when = f"\n📅 {short_date(tx.occurred_at, sv.today_local())}"
    lines = [
        f"{icon} *{label}* · #{tx.id}",
        f"*{money(tx.amount_cents, cur)}* · {tx.description}",
        f"{cats.emoji(tx.category)} {tx.category} · 🏦 {tx.account.name}{when}",
        "",
        f"Saldo {tx.account.name}: {money(res.balance_after, cur)}",
    ]
    if res.balance_after < 0:
        lines.append("⚠️ _La cuenta quedó en negativo._")
    if res.budget_alert:
        lines += ["", res.budget_alert]
    return Reply("\n".join(lines), buttons=[BTN_UNDO, BTN_SUMMARY])


def _balances(s: Session, user: User) -> Reply:
    accounts = sv.active_accounts(s, user)
    bals = sv.balances(s, user)
    totals: dict[str, int] = {}
    lines = ["💰 *Tus cuentas*", ""]
    for acc in accounts:
        b = bals.get(acc.id, 0)
        totals[acc.currency] = totals.get(acc.currency, 0) + b
        star = " ⭐" if acc.id == user.default_account_id else ""
        lines.append(f"🏦 {acc.name}{star}: *{money(b, acc.currency)}*")
    lines.append("")
    for cur, total in totals.items():
        lines.append(f"*Total {cur}: {money(total, cur)}*")
    lines.append("\n_⭐ = cuenta principal_")
    return Reply("\n".join(lines), buttons=[BTN_MOVES, BTN_SUMMARY])


def _tx_line(tx: Transaction, today) -> str:
    cur = tx.account.currency
    when = short_date(tx.occurred_at, today)
    if tx.kind == TRANSFER:
        return f"#{tx.id} 🔁 {money(tx.amount_cents, cur)} · {tx.description} · _{when}_"
    if tx.kind == ADJUST:
        return f"#{tx.id} ⚖️ {money(tx.amount_cents, cur, signed=True)} · {tx.description} ({tx.account.name}) · _{when}_"
    sign = -1 if tx.kind == EXPENSE else 1
    return (f"#{tx.id} {cats.emoji(tx.category)} {money(sign * tx.amount_cents, cur, signed=True)} · "
            f"{tx.description} ({tx.account.name}) · _{when}_")


def _transactions(s: Session, user: User, limit: int, account: str | None) -> Reply:
    txs = sv.recent_transactions(s, user, limit, account)
    if not txs:
        return Reply("📭 Todavía no hay movimientos. Probá con _gasté 1.500 en café_.")
    today = sv.today_local()
    lines = [f"🧾 *Últimos {len(txs)} movimientos*", ""]
    lines += [_tx_line(t, today) for t in txs]
    lines.append("\n_Para borrar uno: borrar #número_")
    return Reply("\n".join(lines), buttons=[BTN_BALANCE, BTN_SUMMARY])


def _summary(s: Session, user: User, period_text: str, only_expenses: bool) -> Reply:
    today = sv.today_local()
    start, end, label = parse_period(period_text, today)
    data = sv.summarize(s, user, start, end)
    if not data:
        return Reply(f"📭 No hay ingresos ni gastos en {label}.")
    pstart, pend = sv.previous_period(start, end, today)
    lines = [f"📊 *Resumen de {label}*"]
    for cur, cs in sorted(data.items(), key=lambda kv: kv[0] != settings.default_currency):
        if len(data) > 1:
            lines.append(f"\n— *{cur}* —")
        lines.append("")
        if not only_expenses:
            net = cs.income - cs.expense
            lines.append(f"💰 Ingresos: *{money(cs.income, cur)}*")
        lines.append(f"💸 Gastos: *{money(cs.expense, cur)}*")
        if not only_expenses:
            lines.append(f"{'📈' if net >= 0 else '📉'} Balance: *{money(net, cur, signed=True)}*")
            if cs.income:
                lines.append(f"🐷 Tasa de ahorro: {pct(max(net, 0), cs.income)}")
        prev = sv.expenses_between(s, user, pstart, pend, cur)
        if prev and cs.expense:
            change = (cs.expense - prev) * 100 / prev
            arrow = "🔺" if change > 0 else "🔻"
            lines.append(f"{arrow} {abs(round(change))}% de gasto vs. período anterior ({money(prev, cur)})")
        days = max(1, (min(end, today + timedelta(days=1)) - start).days)
        if cs.expense and days > 1:
            lines.append(f"📆 Promedio diario: {money(round(cs.expense / days, -2), cur)}")

        if cs.by_category:
            lines += ["", "*Gastos por categoría*"]
            for cat, amount in sorted(cs.by_category.items(), key=lambda kv: -kv[1]):
                ratio = amount / cs.expense if cs.expense else 0
                lines.append(f"{cats.emoji(cat)} {cat}: {money(amount, cur)} · {pct(amount, cs.expense)}")
                lines.append(f"{bar(ratio)}")
        if cs.income_by_category and not only_expenses:
            lines += ["", "*Ingresos por categoría*"]
            for cat, amount in sorted(cs.income_by_category.items(), key=lambda kv: -kv[1]):
                lines.append(f"{cats.emoji(cat)} {cat}: {money(amount, cur)}")
        if cs.biggest:
            lines += ["", "*Mayores gastos*"]
            for t in cs.biggest:
                lines.append(f"• {money(t.amount_cents, cur)} · {t.description} · _{short_date(t.occurred_at, today)}_")

    # Presupuestos solo para el mes en curso
    if start == today.replace(day=1) and (end - start).days >= 28:
        status = sv.budgets_status(s, user, today)
        if status:
            lines += ["", "*Presupuestos*"]
            for b, spent in status:
                lines.append(_budget_line(b.category, spent, b.amount_cents))
    return Reply("\n".join(lines), buttons=[BTN_MOVES, ("exportar", "📤 Exportar CSV")])


def _budget_line(category: str, spent: int, limit: int) -> str:
    ratio = spent / limit if limit else 0
    flag = "🚨" if ratio >= 1 else ("⚠️" if ratio >= 0.8 else "✅")
    return (f"{flag} {cats.emoji(category)} {category}: {money(spent)} / {money(limit)}\n"
            f"{bar(ratio)} {round(ratio * 100)}%")


def _budgets(s: Session, user: User) -> Reply:
    status = sv.budgets_status(s, user)
    if not status:
        return Reply("🎯 No tenés presupuestos. Creá uno con _presupuesto comida 80.000_.")
    today = sv.today_local()
    left = sv.days_left_in_month(today)
    lines = ["🎯 *Presupuestos del mes*", ""]
    total_limit = total_spent = 0
    for b, spent in status:
        lines.append(_budget_line(b.category, spent, b.amount_cents))
        remaining = b.amount_cents - spent
        if remaining > 0 and left:
            lines.append(f"_Podés gastar ~{money(remaining // left)} por día_")
        lines.append("")
        total_limit += b.amount_cents
        total_spent += spent
    lines.append(f"*Total:* {money(total_spent)} / {money(total_limit)} · quedan {left} días")
    return Reply("\n".join(lines), buttons=[BTN_SUMMARY])
