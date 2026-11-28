# 💰 Bot de Finanzas Personales (Telegram / WhatsApp)

Asistente que registra tus finanzas conversando por **Telegram** (recomendado) o WhatsApp, en español rioplatense:
cuentas, gastos, ingresos, transferencias, presupuestos y reportes.

```
vos › gasté 3.500 en el super con mp
bot › 💸 Gasto registrado · #12
      $ 3.500 · Super
      🛒 Supermercado · 🏦 Mercado Pago
      Saldo Mercado Pago: $ 46.500
      [↩️ Deshacer] [📊 Resumen del mes]
```

## ✨ Funcionalidades

| Área | Qué hace |
|---|---|
| **Lenguaje natural** | Entiende _gasté_, _pagué_, _cobré_, _me pagaron_, _-500_, _+500_ o un número solo (= gasto) |
| **Montos argentinos** | `1.500`, `1500,50`, `15k`, `2 lucas`, `1,2 palos`, `$ 3.000` |
| **Fechas** | `hoy`, `ayer`, `anteayer`, `15/11`, `15/11/2026` |
| **Cuentas** | Múltiples cuentas (efectivo, bancos, billeteras), multimoneda (ARS, USD, EUR…), cuenta principal, alias (`mp` → Mercado Pago) |
| **Transferencias** | Entre cuentas, con cotización si cambian de moneda (`pasar 100 de dólares a banco a 1.150`) |
| **Categorías automáticas** | ~25 categorías detectadas por palabras clave (nafta → Transporte, netflix → Suscripciones). Forzar con `#categoria` |
| **Presupuestos** | Límite mensual por categoría, alertas al 80% y al 100%, cuánto podés gastar por día |
| **Reportes** | Resumen del mes / semana / mes pasado / cualquier mes / año: ingresos, gastos, balance, tasa de ahorro, comparación con el período anterior, ranking por categoría con barras, mayores gastos |
| **Exportar** | Planilla CSV (abre directo en Excel) enviada como documento por WhatsApp |
| **Correcciones** | `deshacer`, `borrar #12`, `categoria #12 regalos`, `ajustar saldo banco 152.300` |
| **Botones** | Respuestas con botones interactivos de WhatsApp (Deshacer, Saldos, Resumen…) |

### Seguridad y robustez
- ✅ Validación de firma `X-Hub-Signature-256` de Meta (`WHATSAPP_APP_SECRET`).
- ✅ Lista blanca de números autorizados (`ALLOWED_NUMBERS`): nadie más puede usar tu bot.
- ✅ Idempotencia: los reintentos de webhook de Meta no duplican movimientos.
- ✅ Respuesta inmediata `200` a Meta y procesamiento en segundo plano.
- ✅ Importes en centavos enteros (sin errores de redondeo).
- ✅ Datos aislados por número de teléfono (multiusuario).
- ✅ 70 tests automatizados.

## 🚀 Probalo en 1 minuto (sin WhatsApp)

```bash
cd finanzas-bot
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m app.cli          # simulador interactivo en la terminal
pytest                     # corre los tests
```

## ✈️ Usarlo en Telegram (recomendado, 5 minutos)

1. En Telegram, abrí **@BotFather** → `/newbot` → elegí un nombre y un usuario terminado en `bot`.
   Te da un **token** (`123456:ABC...`).
2. Configurá el `.env`:
   ```bash
   cp .env.example .env      # y pegá el token en TELEGRAM_TOKEN
   ```
3. Arrancalo:
   ```bash
   python -m app.telegram_bot          # o: docker compose up -d
   ```
4. Escribile `/start` a tu bot. Te va a contestar que es privado y te dice **tu ID**: ponelo en
   `TELEGRAM_ALLOWED_IDS` y reiniciá. Desde ahí, solo vos podés usarlo.

No necesita dominio, HTTPS ni abrir puertos (usa *long polling*): corre en tu compu, un VPS,
una Raspberry Pi o cualquier servicio que mantenga un proceso encendido.

## 📱 Conectarlo a WhatsApp (Cloud API oficial de Meta)

> ⚠️ Meta exige **verificar el negocio** (documentación fiscal y sitio web) incluso para el número de prueba
> (error `131031 Business Account locked`). Para uso personal, Telegram es mucho más simple.


1. **Creá la app**: entrá a <https://developers.facebook.com/apps> → *Crear app* → tipo **Empresa** → agregá el producto **WhatsApp**.
2. **Datos de la API**: en *WhatsApp → Configuración de la API* copiá el **Phone number ID** y un **token de acceso**.
   El token temporal dura 24 h; para producción creá un *Usuario del sistema* en el Business Manager con permiso
   `whatsapp_business_messaging` y generá un token permanente.
3. **Número de prueba**: en esa misma pantalla agregá tu celular como destinatario permitido.
4. **App Secret**: *Configuración de la app → Básica → Clave secreta de la app*.
5. **Configurá el `.env`**:
   ```bash
   cp .env.example .env   # y completá los valores
   ```
6. **Levantá el servidor** (elegí uno):
   ```bash
   docker compose up -d --build                  # con Docker
   uvicorn app.main:app --host 0.0.0.0 --port 8000   # sin Docker
   ```
7. **Exponelo por HTTPS** (Meta lo exige). Para probar localmente:
   ```bash
   ngrok http 8000          # o: cloudflared tunnel --url http://localhost:8000
   ```
   En producción podés desplegarlo en Railway, Render, Fly.io o un VPS con Caddy/Nginx.
8. **Webhook**: en *WhatsApp → Configuración* poné
   - URL de devolución de llamada: `https://TU-DOMINIO/webhook`
   - Token de verificación: el mismo valor de `WHATSAPP_VERIFY_TOKEN`
   - Suscribite al campo **messages**.
9. ¡Mandale *hola* al número de WhatsApp de tu app! 🎉

> 🇦🇷 **Números argentinos**: WhatsApp los entrega como `549XXXXXXXXXX`. Si al responder Meta devuelve el error
> *131030 (Recipient phone number not in allowed list)*, poné `FIX_ARGENTINA_NUMBERS=true` (envía a `54XXXXXXXXXX`).

## 💬 Guía de comandos

```
REGISTRAR
  gasté 3.500 en el super            → gasto (cuenta principal)
  pagué 45.000 de alquiler con banco → gasto en la cuenta "banco"
  1500 café                          → sin verbo = gasto
  ayer 12k pedidosya con mp          → con fecha y cuenta
  3500 flores para mamá #regalos     → categoría manual
  cobré 850k sueldo en galicia       → ingreso
  +120.000 freelance                 → ingreso
  transferir 20.000 de banco a efectivo
  pasar 100 de dólares a banco a 1.150

CONSULTAR
  saldo | saldo banco | cuentas
  movimientos | movimientos 20 | movimientos de mp
  resumen | resumen semana | resumen mes pasado | resumen octubre | resumen año
  gastos | gastos semana
  exportar | exportar octubre
  presupuestos | categorias

CUENTAS
  nueva cuenta Banco Galicia 150.000      (saldo inicial opcional)
  nueva cuenta Ahorro USD 500             (otra moneda)
  cuenta principal banco
  renombrar cuenta mp a Mercado Pago
  archivar cuenta Brubank
  ajustar saldo banco 152.300             (concilia con el saldo real)

PRESUPUESTOS
  presupuesto comida 80.000
  borrar presupuesto comida

CORREGIR
  deshacer                  → borra el último movimiento
  borrar #12
  categoria #12 regalos
```

## 🏗️ Arquitectura

```
finanzas-bot/
├── app/
│   ├── telegram_bot.py # Bot de Telegram (long polling, botones inline, documentos)
│   ├── main.py        # FastAPI: webhook de WhatsApp GET (verificación) y POST (mensajes)
│   ├── whatsapp.py    # Cliente Cloud API: texto, botones, documentos, firma
│   ├── handlers.py    # Intención → respuesta formateada para WhatsApp
│   ├── parser.py      # Lenguaje natural → intención (montos, fechas, verbos)
│   ├── services.py    # Lógica de negocio: cuentas, saldos, reportes, presupuestos
│   ├── categories.py  # Catálogo de categorías y detección por palabras clave
│   ├── models.py      # SQLAlchemy: User, Account, Transaction, Budget
│   ├── textutils.py   # Normalización y parseo de montos
│   ├── formatting.py  # Formato de dinero, barras y fechas
│   ├── config.py      # Configuración por variables de entorno
│   └── cli.py         # Simulador por consola
├── tests/             # pytest
├── Dockerfile · docker-compose.yml · .env.example
```

**Flujo**: Meta → `POST /webhook` → se valida la firma → se responde `200` → en segundo plano:
deduplicación → lista blanca → `parser` → `services` → `handlers` → `whatsapp.send_reply`.

Los saldos no se guardan: se calculan siempre a partir de los movimientos, así nunca quedan desincronizados.
Los saldos iniciales y las conciliaciones se registran como movimientos de tipo *ajuste*.

## 🗺️ Ideas para seguir
- Resumen semanal automático (cron que llame a `services.summarize` y envíe una plantilla).
- Gastos recurrentes (alquiler, suscripciones) y recordatorios de vencimientos.
- Tarjetas de crédito con cierre/vencimiento y cuotas.
- Notas de voz (transcripción) y fotos de tickets (OCR).
- Panel web con gráficos sobre la misma base de datos.
