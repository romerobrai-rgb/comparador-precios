"""Catálogo de categorías y detección automática por palabras clave."""
from __future__ import annotations

from .textutils import contains_phrase, normalize

# nombre -> (emoji, palabras clave)
EXPENSE_CATEGORIES: dict[str, tuple[str, list[str]]] = {
    "Supermercado": ("🛒", ["super", "supermercado", "almacen", "verduleria", "carniceria",
                           "chino", "mercado", "coto", "carrefour", "jumbo", "dia", "disco",
                           "changomas", "vea", "dietetica", "fiambreria", "polleria"]),
    "Comida y salidas": ("🍽️", ["comida", "almuerzo", "cena", "desayuno", "merienda", "cafe",
                               "restaurante", "resto", "delivery", "pedidosya", "rappi", "pizza",
                               "empanadas", "helado", "panaderia", "kiosco", "birra", "cerveza",
                               "bar", "hamburguesa", "sushi", "mcdonalds", "burger"]),
    "Transporte": ("🚗", ["nafta", "combustible", "uber", "cabify", "didi", "taxi", "remis",
                         "colectivo", "sube", "subte", "tren", "peaje", "estacionamiento",
                         "cochera", "mecanico", "gomeria", "lavadero", "ypf", "shell", "axion",
                         "seguro auto", "vtv"]),
    "Hogar": ("🏠", ["alquiler", "expensas", "ferreteria", "limpieza", "muebles", "bazar",
                    "electrodomestico", "plomero", "electricista", "mantenimiento"]),
    "Servicios": ("💡", ["luz", "gas", "agua", "internet", "wifi", "telefono", "celular",
                        "cable", "edenor", "edesur", "metrogas", "naturgy", "aysa", "movistar",
                        "personal", "claro", "fibertel", "telecentro", "flow", "dgtv", "directv"]),
    "Suscripciones": ("📺", ["netflix", "spotify", "disney", "hbo", "max", "youtube",
                            "prime", "icloud", "google one", "chatgpt", "claude", "suscripcion",
                            "paramount", "star", "apple music", "crunchyroll"]),
    "Salud": ("💊", ["farmacia", "medico", "prepaga", "osde", "swiss medical", "galeno",
                    "dentista", "odontologo", "remedios", "medicamentos", "psicologo",
                    "terapia", "analisis", "kinesiologo", "oculista", "anteojos"]),
    "Educación": ("📚", ["curso", "facultad", "colegio", "universidad", "libros", "libro",
                        "escuela", "cuota escolar", "utiles", "capacitacion", "udemy", "clases"]),
    "Ropa": ("👕", ["ropa", "zapatillas", "remera", "pantalon", "zapatos", "campera",
                   "buzo", "jean", "vestido", "camisa", "medias", "calzado"]),
    "Ocio": ("🎉", ["cine", "salida", "boliche", "recital", "teatro", "juego", "steam",
                   "playstation", "entradas", "show", "museo"]),
    "Viajes": ("✈️", ["viaje", "vuelo", "hotel", "airbnb", "pasaje", "vacaciones",
                     "hostel", "excursion"]),
    "Deporte": ("🏋️", ["gimnasio", "gym", "futbol", "padel", "club", "tenis", "natacion",
                      "crossfit", "yoga", "pilates"]),
    "Mascotas": ("🐶", ["veterinaria", "veterinario", "mascota", "perro", "gato",
                       "alimento balanceado", "petshop"]),
    "Cuidado personal": ("💇", ["peluqueria", "barberia", "perfumeria", "cosmeticos",
                               "manicura", "depilacion", "shampoo"]),
    "Regalos": ("🎁", ["regalo", "regalos", "cumple", "cumpleanos"]),
    "Impuestos": ("🧾", ["impuesto", "impuestos", "afip", "arca", "monotributo", "abl",
                        "patente", "rentas", "ganancias", "arba", "agip"]),
    "Tarjetas y deudas": ("💳", ["tarjeta", "visa", "mastercard", "amex", "cuota",
                                "prestamo", "deuda", "credito"]),
    "Tecnología": ("💻", ["computadora", "notebook", "auriculares", "mouse", "teclado",
                         "celu nuevo", "tablet", "monitor", "electronica"]),
}

INCOME_CATEGORIES: dict[str, tuple[str, list[str]]] = {
    "Sueldo": ("💼", ["sueldo", "salario", "aguinaldo", "haberes", "recibo", "nomina", "bono"]),
    "Freelance": ("💻", ["freelance", "cliente", "proyecto", "honorarios", "factura",
                        "trabajo", "changa"]),
    "Ventas": ("🏷️", ["venta", "vendi", "mercadolibre", "marketplace"]),
    "Inversiones": ("📈", ["intereses", "interes", "plazo fijo", "dividendos", "dividendo",
                          "rendimiento", "fci", "cedear", "acciones", "cripto", "staking"]),
    "Reintegros": ("↩️", ["reintegro", "devolucion", "reembolso", "cashback"]),
    "Regalos recibidos": ("🎁", ["regalo", "regalaron", "cumple"]),
    "Alquileres cobrados": ("🏘️", ["alquiler", "inquilino"]),
}

OTHER_EXPENSE = "Otros"
OTHER_INCOME = "Otros ingresos"
ADJUST_CATEGORY = "Ajuste de saldo"
TRANSFER_CATEGORY = "Transferencia"

_EMOJI = {
    **{k: v[0] for k, v in EXPENSE_CATEGORIES.items()},
    **{k: v[0] for k, v in INCOME_CATEGORIES.items()},
    OTHER_EXPENSE: "📦",
    OTHER_INCOME: "💰",
    ADJUST_CATEGORY: "⚖️",
    TRANSFER_CATEGORY: "🔁",
}


def emoji(category: str | None) -> str:
    return _EMOJI.get(category or "", "🏷️")


def _catalog(income: bool):
    return INCOME_CATEGORIES if income else EXPENSE_CATEGORIES


def detect(text: str, income: bool = False) -> str:
    """Detecta la categoría a partir del texto libre."""
    norm = normalize(text)
    # 1) El nombre de la categoría aparece literal
    for name in _catalog(income):
        if contains_phrase(norm, normalize(name)):
            return name
    # 2) Palabras clave (priorizando frases más largas)
    best: tuple[int, str] | None = None
    for name, (_, keywords) in _catalog(income).items():
        for kw in keywords:
            if contains_phrase(norm, kw) and (best is None or len(kw) > best[0]):
                best = (len(kw), name)
    if best:
        return best[1]
    return OTHER_INCOME if income else OTHER_EXPENSE


def resolve_name(text: str) -> str:
    """Convierte lo que escribió el usuario en un nombre de categoría canónico.

    "comida" -> "Comida y salidas", "super" -> "Supermercado". Si no coincide con
    ninguna categoría conocida se usa el texto capitalizado (categoría propia).
    """
    norm = normalize(text).lstrip("#")
    all_names = list(EXPENSE_CATEGORIES) + list(INCOME_CATEGORIES) + [OTHER_EXPENSE, OTHER_INCOME]
    for name in all_names:
        if normalize(name) == norm:
            return name
    for name in all_names:
        if normalize(name).startswith(norm) and len(norm) >= 3:
            return name
    for name, (_, keywords) in {**EXPENSE_CATEGORIES, **INCOME_CATEGORIES}.items():
        if norm in keywords:
            return name
    return text.strip().lstrip("#").capitalize()
