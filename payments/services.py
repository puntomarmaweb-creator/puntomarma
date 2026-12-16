"""
Servicio desacoplado de pagos para Chile (CLP sin decimales).

Soporta:
- Modo `MOCK_PAYMENT=True` para desarrollo local (simula pagos aprobados, pendientes y rechazados).
- Adaptadores listos para integrar **Mercado Pago Chile** y **Flow.cl** mediante redirección + webhooks.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
from typing import Literal
from urllib import request as urllib_request
from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse

from orders.models import Order
from orders.services import cancel_order, confirm_order_payment

PaymentOutcome = Literal["APPROVED", "PENDING", "REJECTED"]


class PaymentGatewayError(Exception):
    """Error de comunicación o validación con la pasarela de pago."""


@dataclass(frozen=True)
class PaymentInitResult:
    redirect_url: str
    provider: str
    reference: str


@dataclass(frozen=True)
class WebhookPayload:
    order_uuid: str
    outcome: PaymentOutcome
    provider: str
    reference: str


def sign_flow_params(params: dict[str, str | int], secret_key: str) -> str:
    """Firma HMAC-SHA256 estándar requerida por la API de Flow.cl."""
    concatenated = "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    return hmac.new(
        secret_key.encode("utf-8"),
        concatenated.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_webhook_signature(raw_body: bytes, received_signature: str, secret: str) -> bool:
    """Verifica firma HMAC-SHA256 de webhooks entrantes."""
    if not secret or not received_signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received_signature.strip())


class MockPaymentGateway:
    provider_name = "mock"

    def create_checkout(self, order: Order, request) -> PaymentInitResult:
        ref = f"MOCK-{order.code}"
        url = reverse("payments:mock_gateway", kwargs={"order_uuid": order.uuid})
        return PaymentInitResult(redirect_url=url, provider=self.provider_name, reference=ref)


class MercadoPagoGateway:
    """
    Adaptador desacoplado para Mercado Pago Chile (Checkout Pro, CLP sin decimales).
    Requiere configurar `MERCADOPAGO_ACCESS_TOKEN` y `MOCK_PAYMENT=False`.
    """

    provider_name = "mercadopago"
    api_url = "https://api.mercadopago.com/checkout/preferences"

    def create_checkout(self, order: Order, request) -> PaymentInitResult:
        token = getattr(settings, "MERCADOPAGO_ACCESS_TOKEN", "")
        if not token:
            raise PaymentGatewayError("Falta configurar MERCADOPAGO_ACCESS_TOKEN.")

        base_url = f"{request.scheme}://{request.get_host()}"
        return_url = f"{base_url}{reverse('orders:detail', kwargs={'order_uuid': order.uuid})}"
        webhook_url = f"{base_url}{reverse('payments:webhook', kwargs={'provider': 'mercadopago'})}"

        mp_items = [
            {
                "title": item.title[:250],
                "quantity": int(item.quantity),
                "currency_id": "CLP",
                "unit_price": int(item.unit_price),
            }
            for item in order.items.all()
        ]
        payload = {
            "items": mp_items,
            "payer": {
                "name": order.customer_name,
                "email": order.customer_email,
            },
            "external_reference": str(order.uuid),
            "back_urls": {
                "success": f"{return_url}?pago=aprobado",
                "pending": f"{return_url}?pago=pendiente",
                "failure": f"{return_url}?pago=rechazado",
            },
            "auto_return": "approved",
            "notification_url": webhook_url,
        }
        req = urllib_request.Request(
            self.api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise PaymentGatewayError(f"Error al crear preferencia en Mercado Pago: {exc}") from exc

        return PaymentInitResult(
            redirect_url=data["init_point"],
            provider=self.provider_name,
            reference=str(data.get("id", "")),
        )


class FlowGateway:
    """
    Adaptador desacoplado para Flow.cl (`/payment/create`, CLP entero).
    Requiere configurar `FLOW_API_KEY`, `FLOW_SECRET_KEY` y `MOCK_PAYMENT=False`.
    """

    provider_name = "flow"

    def create_checkout(self, order: Order, request) -> PaymentInitResult:
        api_key = getattr(settings, "FLOW_API_KEY", "")
        secret_key = getattr(settings, "FLOW_SECRET_KEY", "")
        api_url = getattr(settings, "FLOW_API_URL", "https://www.flow.cl/api").rstrip("/")
        if not api_key or not secret_key:
            raise PaymentGatewayError("Falta configurar FLOW_API_KEY y FLOW_SECRET_KEY.")

        base_url = f"{request.scheme}://{request.get_host()}"
        params: dict[str, str | int] = {
            "apiKey": api_key,
            "commerceOrder": str(order.uuid),
            "subject": f"Orden {order.code} - Punto Marma",
            "currency": "CLP",
            "amount": int(order.total_amount),
            "email": order.customer_email,
            "urlConfirmation": f"{base_url}{reverse('payments:webhook', kwargs={'provider': 'flow'})}",
            "urlReturn": f"{base_url}{reverse('orders:detail', kwargs={'order_uuid': order.uuid})}",
        }
        params["s"] = sign_flow_params(params, secret_key)

        req = urllib_request.Request(
            f"{api_url}/payment/create",
            data=urlencode(params).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise PaymentGatewayError(f"Error al iniciar pago en Flow: {exc}") from exc

        token = data.get("token", "")
        redirect_url = f"{data['url']}?token={token}"
        return PaymentInitResult(
            redirect_url=redirect_url,
            provider=self.provider_name,
            reference=str(data.get("flowOrder", token)),
        )


def get_payment_gateway():
    if getattr(settings, "MOCK_PAYMENT", True):
        return MockPaymentGateway()

    provider = getattr(settings, "PAYMENT_PROVIDER", "mercadopago").lower()
    if provider == "flow":
        return FlowGateway()
    if provider == "mercadopago":
        return MercadoPagoGateway()
    return MockPaymentGateway()


def initiate_payment(order: Order, request) -> PaymentInitResult:
    gateway = get_payment_gateway()
    result = gateway.create_checkout(order, request)
    order.payment_provider = result.provider
    if result.reference and not order.payment_reference:
        order.payment_reference = result.reference
    order.save(update_fields=["payment_provider", "payment_reference", "updated_at"])
    return result


def apply_payment_outcome(
    order: Order,
    outcome: PaymentOutcome,
    *,
    provider: str = "mock",
    reference: str = "",
) -> Order:
    """Aplica el resultado reportado por el simulador o webhook sobre la orden."""
    if outcome == "APPROVED":
        return confirm_order_payment(
            order.id,
            provider=provider,
            payment_reference=reference or f"{provider.upper()}-{order.code}",
        )
    if outcome == "REJECTED":
        return cancel_order(order.id, mark_expired=False)

    # PENDING: conserva la reserva temporal vigente y registra el proveedor/referencia
    order.payment_provider = provider
    if reference:
        order.payment_reference = reference
    order.save(update_fields=["payment_provider", "payment_reference", "updated_at"])
    return order

