import json

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from orders.models import Order
from orders.services import OrderDomainError, expire_stale_orders
from .services import (
    PaymentGatewayError,
    apply_payment_outcome,
    initiate_payment,
    verify_webhook_signature,
)


def start_payment(request, order_uuid):
    expire_stale_orders()
    order = get_object_or_404(Order, uuid=order_uuid)
    if not order.is_payable:
        messages.info(request, "Esta orden ya no admite pagos pendientes.")
        return redirect("orders:detail", order_uuid=order.uuid)
    try:
        result = initiate_payment(order, request)
        return redirect(result.redirect_url)
    except PaymentGatewayError as exc:
        messages.error(request, str(exc))
        return redirect("orders:detail", order_uuid=order.uuid)


def mock_gateway_view(request, order_uuid):
    if not getattr(settings, "MOCK_PAYMENT", True):
        raise Http404("El simulador de pagos solo está activo con MOCK_PAYMENT=True.")

    expire_stale_orders()
    order = get_object_or_404(Order.objects.prefetch_related("items"), uuid=order_uuid)

    if request.method == "POST":
        outcome = request.POST.get("outcome", "APPROVED").upper()
        if outcome not in {"APPROVED", "PENDING", "REJECTED"}:
            return HttpResponseBadRequest("Resultado inválido.")

        try:
            updated = apply_payment_outcome(
                order,
                outcome,  # type: ignore[arg-type]
                provider="mock",
                reference=f"MOCK-{outcome}-{order.code}",
            )
            if updated.status == Order.Status.PAID:
                messages.success(request, "¡Pago aprobado! Tu compra/reserva ha quedado confirmada.")
            elif updated.status == Order.Status.CANCELLED:
                messages.warning(request, "El pago fue rechazado y la orden quedó cancelada.")
            else:
                messages.info(request, "Tu pago sigue pendiente de confirmación.")
        except OrderDomainError as exc:
            messages.error(request, str(exc))

        return redirect("orders:detail", order_uuid=order.uuid)

    return render(request, "payments/mock_gateway.html", {"order": order})


@csrf_exempt
@require_POST
def payment_webhook(request, provider: str):
    """
    Endpoint receptor de notificaciones/webhooks (Mercado Pago, Flow o Mock).
    Verifica firma HMAC-SHA256 en `X-Webhook-Signature` cuando se envía o cuando `MOCK_PAYMENT=False`.
    """
    secret = getattr(settings, "PAYMENT_WEBHOOK_SECRET", "")
    signature = request.headers.get("X-Webhook-Signature", "")

    if not getattr(settings, "MOCK_PAYMENT", True) or signature:
        if not verify_webhook_signature(request.body, signature, secret):
            return HttpResponseForbidden("Firma de webhook inválida.")

    try:
        payload = json.loads(request.body.decode("utf-8")) if request.body else {}
    except json.JSONDecodeError:
        payload = request.POST.dict()

    order_uuid = (
        payload.get("order_uuid")
        or payload.get("external_reference")
        or payload.get("commerceOrder")
    )
    raw_status = str(payload.get("status", "APPROVED")).upper()
    reference = str(payload.get("reference") or payload.get("payment_id") or "")

    if not order_uuid:
        return HttpResponseBadRequest("Falta identificador de orden.")

    status_map = {
        "APPROVED": "APPROVED",
        "PAID": "APPROVED",
        "2": "APPROVED",  # Flow status=2 pagada
        "PENDING": "PENDING",
        "IN_PROCESS": "PENDING",
        "1": "PENDING",
        "REJECTED": "REJECTED",
        "CANCELLED": "REJECTED",
        "3": "REJECTED",
        "4": "REJECTED",
    }
    outcome = status_map.get(raw_status, "PENDING")

    order = get_object_or_404(Order, uuid=order_uuid)
    try:
        updated = apply_payment_outcome(
            order,
            outcome,  # type: ignore[arg-type]
            provider=provider.lower(),
            reference=reference,
        )
    except OrderDomainError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=409)

    return JsonResponse(
        {
            "ok": True,
            "order_code": updated.code,
            "order_status": updated.status,
        }
    )

