"""
Integración Khipu - Demo Store
================================
Simulación de un comercio real que integra pagos via API de Khipu (v2.0).

Flujo implementado:
  1. Usuario visita la tienda y hace click en "Pagar con Khipu"
  2. El servidor crea un cobro via POST /api/2.0/payments (autenticación HMAC-SHA256)
  3. El usuario es redirigido a la URL de pago de Khipu
  4. El usuario completa el pago en Khipu (usando DemoBank en modo desarrollador)
  5. Khipu redirige al usuario de vuelta a /pago-exitoso (return_url)
  6. Khipu notifica al servidor via POST /webhook (notify_url) con los datos de conciliación
  7. El servidor verifica la conciliation_date y activa el producto

Nota sobre versión de API:
  Se usa la API v2.0 con autenticación HMAC-SHA256 (receiver_id + secret).
  La API v3.0 requiere una API key en formato UUID que no está disponible
  en cuentas modo desarrollador — estas solo exponen receiver_id y secret.

Nota sobre ngrok:
  El webhook requiere una URL pública accesible desde internet.
  En desarrollo local se usa ngrok para exponer localhost al exterior.
  En producción, NGROK_URL se reemplaza por el dominio real del comercio.
"""

from flask import Flask, request, jsonify, redirect, render_template_string
import requests
import hmac
import hashlib
import urllib.parse

app = Flask(__name__)

# ================================================================
# CONFIGURACIÓN
# Reemplazar con las credenciales del portal developer de Khipu
# y la URL pública generada por ngrok antes de correr la app.
# ================================================================
KHIPU_SECRET = "6fbe7ee6b25d504d4ab67bb03c9d634d72d8c663"           # Llave secreta (formato hex, 40 chars)
KHIPU_RECEIVER_ID = "517237"                                        # Id de cobrador (numérico)
NGROK_URL = "https://catfight-spoof-bakeshop.ngrok-free.dev"        # Ej: https://abc123.ngrok.io

KHIPU_API_URL = "https://khipu.com/api/2.0/payments"


def generar_firma_hmac(secret, receiver_id, method, url, params):
    """
    Genera la firma HMAC-SHA256 requerida por la API v2.0 de Khipu.

    Construcción del string a firmar:
      METHOD & percentEncode(url) & key1=val1 & key2=val2 ...
    Los parámetros se ordenan alfabéticamente y se percent-encodean individualmente.
    El header Authorization final tiene formato: receiver_id:firma_hex

    Referencia: https://docs.khipu.com/portal/es/v2/signing-requests/
    """
    to_sign = f"{method.upper()}&{urllib.parse.quote(url, safe='')}"
    for key in sorted(params.keys()):
        to_sign += f"&{urllib.parse.quote(key, safe='')}={urllib.parse.quote(str(params[key]), safe='')}"

    signature = hmac.new(
        secret.encode("utf-8"),
        to_sign.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    return f"{receiver_id}:{signature}"


# ================================================================
# TIENDA - Página principal con el producto y botón de pago
# ================================================================
@app.route("/")
def index():
    html = """
    <!DOCTYPE html>
    <html lang="es">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Demo Store - Integración Khipu</title>
        <style>
            * { box-sizing: border-box; margin: 0; padding: 0; }
            body { font-family: 'Segoe UI', sans-serif; background: #f5f7fa;
                   display: flex; justify-content: center; align-items: center; min-height: 100vh; }
            .store { background: white; border-radius: 16px; padding: 40px; max-width: 420px;
                     width: 100%; box-shadow: 0 4px 24px rgba(0,0,0,0.08); text-align: center; }
            .logo { font-size: 48px; margin-bottom: 16px; }
            h1 { color: #1a1a2e; font-size: 22px; margin-bottom: 8px; }
            .subtitle { color: #666; font-size: 14px; margin-bottom: 32px; }
            .product { background: #f8fafc; border-radius: 12px; padding: 24px;
                       margin-bottom: 24px; border: 1px solid #e2e8f0; }
            .product-name { font-weight: 600; font-size: 18px; color: #1a1a2e; margin-bottom: 8px; }
            .product-desc { color: #666; font-size: 13px; margin-bottom: 16px; }
            .price { font-size: 32px; font-weight: 700; color: #7c3aed; }
            .price span { font-size: 16px; font-weight: 400; color: #666; }
            .btn-pay { display: inline-block; background: #7c3aed; color: white; padding: 14px 32px;
                       border-radius: 8px; font-weight: 600; font-size: 16px; width: 100%;
                       border: none; cursor: pointer; transition: background 0.2s; }
            .btn-pay:hover { background: #6d28d9; }
            .secure { margin-top: 16px; font-size: 12px; color: #999;
                      display: flex; align-items: center; justify-content: center; gap: 6px; }
        </style>
    </head>
    <body>
        <div class="store">
            <div class="logo">🛍️</div>
            <h1>Demo Store</h1>
            <p class="subtitle">Integración de pagos con Khipu API v2.0</p>
            <div class="product">
                <div class="product-name">Suscripción Premium</div>
                <div class="product-desc">Acceso completo por 30 días a todos los servicios</div>
                <div class="price">$1.000 <span>CLP</span></div>
            </div>
            <form action="/crear-pago" method="POST">
                <button type="submit" class="btn-pay">Pagar con Khipu</button>
            </form>
            <p class="secure">🔒 Pago seguro procesado por Khipu</p>
        </div>
    </body>
    </html>
    """
    return render_template_string(html)


# ================================================================
# CREAR PAGO
# Llama a la API de Khipu para crear el cobro y redirige al usuario
# a la URL de pago retornada por Khipu.
# ================================================================
@app.route("/crear-pago", methods=["POST"])
def crear_pago():
    params = {
        "subject": "Suscripción Premium - Demo Store",
        "currency": "CLP",
        "amount": "1000",
        "body": "Acceso completo por 30 días a todos los servicios.",
        "return_url": f"{NGROK_URL}/pago-exitoso",
        "cancel_url": f"{NGROK_URL}/pago-cancelado",
        "notify_url": f"{NGROK_URL}/webhook",
        "notify_api_version": "3.0",
        "transaction_id": "DEMO-001"
    }

    authorization = generar_firma_hmac(
        KHIPU_SECRET, KHIPU_RECEIVER_ID, "POST", KHIPU_API_URL, params
    )

    headers = {
        "Authorization": authorization,
        "Content-Type": "application/x-www-form-urlencoded"
    }

    try:
        response = requests.post(KHIPU_API_URL, data=params, headers=headers)
        print(f"[KHIPU] Status: {response.status_code}")
        print(f"[KHIPU] Response: {response.text}")

        if response.status_code == 201:
            data = response.json()
            payment_url = data.get("payment_url")
            if payment_url:
                return redirect(payment_url)

        return f"""
            <h2>Error al crear el pago ({response.status_code})</h2>
            <pre>{response.text}</pre>
            <a href='/'>← Volver</a>
        """, 500

    except Exception as e:
        print(f"[ERROR] {e}")
        return f"<h2>Error de conexión</h2><p>{str(e)}</p>", 500


# ================================================================
# PÁGINA DE RETORNO (return_url)
# Khipu redirige al usuario aquí después del pago.
# IMPORTANTE: Esta redirección NO confirma el pago.
# La confirmación real llega via webhook (/webhook).
# No se debe activar el producto aquí — solo informar al usuario.
# ================================================================
@app.route("/pago-exitoso")
def pago_exitoso():
    html = """
    <!DOCTYPE html>
    <html lang="es">
    <head>
        <meta charset="UTF-8"><title>Pago en verificación</title>
        <style>
            body { font-family: 'Segoe UI', sans-serif; background: #f5f7fa;
                   display: flex; justify-content: center; align-items: center;
                   min-height: 100vh; text-align: center; }
            .card { background: white; border-radius: 16px; padding: 48px 40px;
                    max-width: 400px; box-shadow: 0 4px 24px rgba(0,0,0,0.08); }
            .icon { font-size: 64px; margin-bottom: 16px; }
            h1 { color: #1a1a2e; margin-bottom: 12px; }
            p { color: #666; line-height: 1.6; }
            .note { background: #fef3cd; border-radius: 8px; padding: 12px 16px;
                    margin-top: 20px; font-size: 13px; color: #856404; text-align: left; }
            a { display: inline-block; margin-top: 24px; color: #7c3aed;
                text-decoration: none; font-weight: 600; }
        </style>
    </head>
    <body>
        <div class="card">
            <div class="icon">⏳</div>
            <h1>Pago en verificación</h1>
            <p>Tu pago fue recibido y está siendo verificado por Khipu.</p>
            <div class="note">
                ⚠️ <strong>Nota:</strong> El producto se activa únicamente cuando Khipu
                confirma el pago via webhook — no al llegar a esta página.
                Esto previene activaciones por redirecciones no verificadas.
            </div>
            <a href="/">← Volver a la tienda</a>
        </div>
    </body>
    </html>
    """
    return render_template_string(html)


# ================================================================
# PÁGINA DE CANCELACIÓN (cancel_url)
# Khipu redirige aquí si el usuario decide no completar el pago.
# ================================================================
@app.route("/pago-cancelado")
def pago_cancelado():
    html = """
    <!DOCTYPE html>
    <html lang="es">
    <head>
        <meta charset="UTF-8"><title>Pago cancelado</title>
        <style>
            body { font-family: 'Segoe UI', sans-serif; background: #f5f7fa;
                   display: flex; justify-content: center; align-items: center;
                   min-height: 100vh; text-align: center; }
            .card { background: white; border-radius: 16px; padding: 48px 40px;
                    max-width: 400px; box-shadow: 0 4px 24px rgba(0,0,0,0.08); }
            .icon { font-size: 64px; margin-bottom: 16px; }
            h1 { color: #1a1a2e; margin-bottom: 12px; }
            p { color: #666; }
            a { display: inline-block; margin-top: 24px; background: #7c3aed; color: white;
                padding: 12px 28px; border-radius: 8px; text-decoration: none; font-weight: 600; }
        </style>
    </head>
    <body>
        <div class="card">
            <div class="icon">❌</div>
            <h1>Pago cancelado</h1>
            <p>El pago no fue completado.<br>Puedes intentarlo nuevamente.</p>
            <a href="/">Intentar de nuevo</a>
        </div>
    </body>
    </html>
    """
    return render_template_string(html)


# ================================================================
# WEBHOOK (notify_url)
# Khipu llama a este endpoint cuando el pago ha sido conciliado.
# Es el único punto donde se puede confirmar un pago de forma segura.
#
# La presencia de conciliation_date en el payload indica que el pago
# fue verificado y conciliado exitosamente por Khipu.
#
# Khipu espera HTTP 200 en menos de 30 segundos.
# Si no lo recibe, reintenta la notificación por hasta 2 días.
# ================================================================
@app.route("/webhook", methods=["POST"])
def webhook():
    print("\n" + "="*50)
    print("[WEBHOOK] Notificación recibida de Khipu")
    print("="*50)

    data = request.get_json()
    print(f"[WEBHOOK] Payload: {data}")

    if data:
        payment_id       = data.get("payment_id")
        conciliation_date = data.get("conciliation_date")
        amount           = data.get("amount")
        payer_name       = data.get("payer_name")
        bank             = data.get("bank")
        transaction_id   = data.get("transaction_id")

        print(f"[WEBHOOK] Payment ID:     {payment_id}")
        print(f"[WEBHOOK] Transaction ID: {transaction_id}")
        print(f"[WEBHOOK] Monto:          {amount} CLP")
        print(f"[WEBHOOK] Pagador:        {payer_name} via {bank}")
        print(f"[WEBHOOK] Conciliación:   {conciliation_date}")

        if conciliation_date:
            # Pago confirmado — aquí va la lógica real:
            # activar suscripción, enviar email, registrar en base de datos, etc.
            print(f"[WEBHOOK] ✅ PAGO CONFIRMADO — Activando producto para {payment_id}")
        else:
            print(f"[WEBHOOK] ⚠️ Sin fecha de conciliación — producto no activado")

    # Responder 200 para que Khipu no reintente la notificación
    return jsonify({"status": "received"}), 200


if __name__ == "__main__":
    print("🚀 Demo Store corriendo en http://localhost:8080")
    print(f"📡 Webhook URL: {NGROK_URL}/webhook")
    app.run(debug=True, port=8080)