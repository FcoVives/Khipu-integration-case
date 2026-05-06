# Integración Khipu — Demo Store

Simulación de un comercio real que implementa el flujo completo de pagos via API de Khipu, incluyendo creación de cobros, redirección al usuario, y recepción de confirmaciones via webhook.

## Stack

- **Python 3** + **Flask** — servidor web y manejo de rutas
- **Requests** — llamadas HTTP a la API de Khipu
- **HMAC-SHA256** — firma de autenticación requerida por la API v2.0
- **Ngrok** — exposición del webhook local a internet durante desarrollo

## Flujo de pago implementado

```
Usuario visita la tienda (/)
        ↓
Click en "Pagar con Khipu"
        ↓
App firma la request con HMAC-SHA256 y llama a POST /api/2.0/payments
        ↓
Khipu retorna payment_url → App redirige al usuario
        ↓
Usuario paga en Khipu (DemoBank en modo desarrollador)
        ↓
Khipu redirige al usuario → /pago-exitoso (return_url)  ← solo informativo
        ↓  (en paralelo)
Khipu notifica al servidor → /webhook (notify_url)  ← aquí se confirma el pago
        ↓
App verifica conciliation_date y activa el producto ✅
```

> **Principio clave:** el producto **nunca** se activa cuando el usuario llega a `/pago-exitoso`. Solo se activa al recibir el webhook con `conciliation_date` presente. Esto evita activaciones por redirecciones no verificadas — uno de los errores más comunes en integraciones de pasarelas de pago.

## Sobre la versión de API utilizada

Este proyecto usa la **API v2.0** de Khipu con autenticación **HMAC-SHA256**.

La API v3.0 de Khipu requiere una API key en formato UUID (`x-api-key`). Sin embargo, las cuentas en **modo desarrollador** solo exponen `receiver_id` y `secret` (formato hex) — no generan una API key UUID. Tras verificar la documentación oficial y confirmar el comportamiento con la API v3.0 (respuesta 403 vacía), se optó por la API v2.0 que sí es compatible con cuentas developer y está completamente documentada.

## Sobre el uso de ngrok

El webhook de Khipu requiere una URL pública accesible desde internet. Durante el desarrollo local, **ngrok** actúa como túnel: expone `localhost:8080` con una URL HTTPS pública temporal que Khipu puede alcanzar.

En producción, `NGROK_URL` se reemplaza por el dominio real del servidor del comercio.

## Instalación

```bash
pip install flask requests
```

Para el webhook, instalar ngrok desde [ngrok.com](https://ngrok.com) y autenticar:

```bash
ngrok config add-authtoken TU_TOKEN
```

## Configuración

En `app.py`, reemplazar las tres variables al inicio del archivo:

```python
KHIPU_SECRET      = "TU_SECRET_AQUI"      # Llave secreta del portal developer (hex, 40 chars)
KHIPU_RECEIVER_ID = "TU_RECEIVER_ID"      # Id de cobrador del portal developer
NGROK_URL         = "TU_URL_NGROK_AQUI"   # URL HTTPS generada por ngrok
```

## Ejecución

```bash
# Terminal 1 — levantar ngrok
ngrok http 8080
# Copiar la URL https://... y pegarla en NGROK_URL del app.py

# Terminal 2 — levantar la app
python flask_app2.py
```

Abrir `http://localhost:8080` en el navegador.

## Endpoints

| Ruta | Método | Descripción |
|------|--------|-------------|
| `/` | GET | Tienda con producto y botón de pago |
| `/crear-pago` | POST | Crea cobro en Khipu via API y redirige |
| `/pago-exitoso` | GET | Página informativa post-pago (return_url) |
| `/pago-cancelado` | GET | Página si el usuario cancela (cancel_url) |
| `/webhook` | POST | Recibe confirmación de conciliación de Khipu |

## Autenticación HMAC-SHA256

La API v2.0 de Khipu requiere firmar cada request. El proceso:

1. Construir string: `METHOD & percentEncode(url) & key1=val1 & key2=val2...` (params ordenados alfabéticamente)
2. Firmar con `HMAC-SHA256` usando el `secret` como clave
3. Enviar en header `Authorization`: `receiver_id:firma_hex`

```python
def generar_firma_hmac(secret, receiver_id, method, url, params):
    to_sign = f"{method.upper()}&{urllib.parse.quote(url, safe='')}"
    for key in sorted(params.keys()):
        to_sign += f"&{urllib.parse.quote(key, safe='')}={urllib.parse.quote(str(params[key]), safe='')}"
    signature = hmac.new(secret.encode(), to_sign.encode(), hashlib.sha256).hexdigest()
    return f"{receiver_id}:{signature}"
```
