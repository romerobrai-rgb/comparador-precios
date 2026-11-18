from app import services as sv
from app.models import User


def _user(session):
    return session.query(User).one()


def test_onboarding_creates_cash_account(chat, session):
    out = chat("hola")
    assert "Efectivo" in out
    assert [a.name for a in sv.active_accounts(session, _user(session))] == ["Efectivo"]


def test_full_flow_balances(chat, session):
    chat("hola")
    chat("nueva cuenta Banco Galicia 100.000")
    chat("nueva cuenta Mercado Pago")
    out = chat("gasté 1.500 en el super con efectivo")
    assert "Supermercado" in out and "Efectivo" in out
    out = chat("pagué 45.000 de alquiler con galicia")
    assert "Hogar" in out and "Banco Galicia" in out and "$ 55.000" in out
    chat("-2300 nafta con mp")
    chat("cobré 850k sueldo en banco")
    chat("transferir 20.000 de galicia a efectivo")
    user = _user(session)
    bals = {a.name: sv.balances(session, user).get(a.id, 0) for a in sv.active_accounts(session, user)}
    assert bals == {"Efectivo": 1850000, "Banco Galicia": 88500000, "Mercado Pago": -230000}


def test_undo_and_delete(chat, session):
    chat("hola")
    chat("1000 cafe")
    chat("2000 taxi")
    assert "Taxi" in chat("deshacer")
    out = chat("movimientos")
    assert "Cafe" in out and "Taxi" not in out
    assert "No encontré" in chat("borrar #999")


def test_budget_alert(chat):
    chat("hola")
    chat("presupuesto comida 10.000")
    assert "presupuesto" not in chat("5000 almuerzo").lower()
    assert "⚠️" in chat("3500 cena")
    assert "Te pasaste" in chat("2000 helado")
    assert "Comida y salidas" in chat("presupuestos")


def test_summary(chat):
    chat("hola")
    chat("cobré 100.000 sueldo")
    chat("25.000 super")
    chat("5.000 uber")
    out = chat("resumen")
    assert "Ingresos: *$ 100.000*" in out
    assert "Gastos: *$ 30.000*" in out
    assert "Supermercado" in out and "Transporte" in out
    assert "Tasa de ahorro: 70%" in out


def test_multi_currency_transfer(chat, session):
    chat("hola")
    chat("nueva cuenta Dólares USD 500")
    assert "cotización" in chat("transferir 100 de dólares a efectivo")
    out = chat("transferir 100 de dólares a efectivo a 1.200")
    assert "$ 120.000" in out
    user = _user(session)
    bals = sv.balances(session, user)
    by_name = {a.name: bals.get(a.id, 0) for a in sv.active_accounts(session, user)}
    assert by_name == {"Efectivo": 12000000, "Dólares": 40000}


def test_adjust_balance(chat):
    chat("hola")
    chat("1000 cafe")
    out = chat("ajustar saldo efectivo 5.000")
    assert "+$ 6.000" in out


def test_ambiguous_account(chat):
    chat("hola")
    chat("nueva cuenta Banco Galicia")
    chat("nueva cuenta Banco Nación")
    assert "varias cuentas" in chat("saldo banco")
    assert "Banco Nación" in chat("saldo nacion")


def test_users_are_isolated(chat, session):
    chat("1000 cafe", phone="111")
    chat("hola", phone="222")
    assert "Todavía no hay movimientos" in chat("movimientos", phone="222")


def test_export_csv(session):
    from app.handlers import handle_message

    handle_message(session, "1", "hola")
    handle_message(session, "1", "1.234,50 café")
    reply = handle_message(session, "1", "exportar")[-1]
    content = reply.document.content.decode("utf-8-sig")
    assert "Café" in content and "-1234,50" in content


def test_recategorize(chat):
    chat("hola")
    chat("3000 flores")
    assert "Regalos" in chat("categoria #1 regalos")


def test_account_name_beats_alias(chat):
    chat("hola")
    chat("nueva cuenta Billetera MP")
    assert "Billetera MP" in chat("cuenta principal billetera")
    assert "Billetera MP" in chat("500 cafe con mp")
