from datetime import date

import pytest

from app.parser import parse, parse_period
from app.textutils import parse_amount

TODAY = date(2026, 11, 18)


@pytest.mark.parametrize("text,cents", [
    ("1500", 150000), ("1.500", 150000), ("1.500,50", 150050), ("1500,5", 150050),
    ("1500.75", 150075), ("1,234.56", 123456), ("15k", 1500000), ("2 lucas", 200000),
    ("1,5 mil", 150000), ("$ 3.000", 300000), ("1.234.567", 123456700), ("1,2 palos", 120000000),
])
def test_amounts(text, cents):
    assert parse_amount(text) == cents


@pytest.mark.parametrize("text,intent", [
    ("gasté 1500 en el super", "expense"),
    ("pague 3000 luz", "expense"),
    ("-2500 nafta", "expense"),
    ("1500 cafe", "expense"),
    ("cobré 850k sueldo", "income"),
    ("+20000 freelance", "income"),
    ("me pagaron 300 usd", "income"),
    ("sueldo 900.000", "income"),
    ("transferí 20.000 de banco a efectivo", "transfer"),
    ("saldo", "balance"), ("cuentas", "list_accounts"),
    ("resumen mes pasado", "summary"), ("movimientos", "list_transactions"),
    ("deshacer", "undo"), ("borrar #4", "delete_transaction"),
    ("presupuesto comida 80000", "set_budget"), ("presupuestos", "list_budgets"),
    ("nueva cuenta Banco Galicia", "create_account"), ("ayuda", "help"), ("hola", "greeting"),
    ("exportar", "export"), ("categoria #3 regalos", "recategorize"),
    ("ajustar saldo banco 100000", "adjust_balance"), ("cualquier cosa", "unknown"),
])
def test_intents(text, intent):
    assert parse(text, TODAY).name == intent


def test_expense_details():
    i = parse("ayer gasté 12.500 en pedidosya con mp", TODAY)
    assert i.data["amount"] == 1250000
    assert i.data["date"] == date(2026, 11, 17)
    assert "pedidosya" in i.data["text"]


def test_date_with_slash():
    i = parse("el 15/11 compré zapatillas 89.999", TODAY)
    assert i.data["date"] == date(2026, 11, 15)
    assert i.data["amount"] == 8999900
    assert i.data["text"] == "zapatillas"


def test_future_date_goes_to_last_year():
    assert parse("20/12 regalo 5000", TODAY).data["date"] == date(2025, 12, 20)


def test_hashtag_category():
    i = parse("3500 flores #regalos", TODAY)
    assert i.data["category"] == "regalos" and i.data["text"] == "flores"


def test_transfer_with_rate():
    i = parse("pasar 100 de dólares a banco a 1.150", TODAY)
    assert i.data == {"amount": 10000, "from": "dólares", "to": "banco", "rate": 1150.0, "date": None}


def test_create_account_with_currency_and_balance():
    i = parse("nueva cuenta Ahorro USD 500", TODAY)
    assert i.data == {"name": "Ahorro", "currency": "USD", "initial": 50000}


def test_periods():
    assert parse_period("resumen", TODAY)[:2] == (date(2026, 11, 1), date(2026, 12, 1))
    assert parse_period("mes pasado", TODAY)[:2] == (date(2026, 10, 1), date(2026, 11, 1))
    assert parse_period("semana", TODAY)[0] == date(2026, 11, 16)
    assert parse_period("diciembre", TODAY)[:2] == (date(2025, 12, 1), date(2026, 1, 1))
    assert parse_period("año", TODAY)[:2] == (date(2026, 1, 1), date(2027, 1, 1))
