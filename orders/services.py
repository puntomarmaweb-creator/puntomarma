"""
Servicios transaccionales de órdenes y ventas unificadas (productos + agendamientos).

Garantiza:
- Bloqueo temporal de horario por 15 minutos (`PENDING_PAYMENT`) al iniciar checkout.
- Validación atómica de stock y disponibilidad horaria con `select_for_update()`.
- Descuento idempotente de stock y confirmación de cita al pasar a `PAID`.
- Liberación de horario y reposición de stock si una orden se cancela o expira.
"""
from datetime import date, time, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from booking.models import Appointment, Service
from booking.services import expire_stale_appointments, is_slot_available
from orders.models import Order, OrderItem
from shop.models import Product


class OrderDomainError(Exception):
    """Error de negocio en el ciclo de vida de una orden."""


class OutOfStockError(OrderDomainError):
    """Stock insuficiente para uno o más productos."""


class SlotUnavailableError(OrderDomainError):
    """El bloque horario solicitado ya no está disponible."""


class OrderPaymentError(OrderDomainError):
    """Error al procesar o confirmar el pago de una orden."""


@transaction.atomic
def expire_stale_orders(now=None) -> int:
    """Marca como EXPIRED órdenes pendientes vencidas y libera sus citas temporales."""
    now = now or timezone.now()
    expire_stale_appointments(now=now)

    stale_orders = list(
        Order.objects.select_for_update().filter(
            status=Order.Status.PENDING,
            expires_at__isnull=False,
            expires_at__lte=now,
        )
    )
    for order in stale_orders:
        order.status = Order.Status.EXPIRED
        order.save(update_fields=["status", "updated_at"])
        Appointment.objects.filter(
            order_items__order=order,
            status=Appointment.Status.PENDING_PAYMENT,
        ).update(status=Appointment.Status.CANCELLED, updated_at=now)

    return len(stale_orders)


@transaction.atomic
def create_order(
    *,
    customer_name: str,
    customer_email: str,
    customer_phone: str,
    shipping_address: str = "",
    notes: str = "",
    product_items: list[dict] | None = None,
    booking_data: dict | None = None,
    now=None,
) -> Order:
    """
    Crea una orden unificada con productos, agendamiento o ambos.

    `product_items`: [{"product_id": int, "quantity": int}, ...]
    `booking_data`: {"service_id": int, "date": date, "start_time": time, "notes": str}
    """
    now = now or timezone.now()
    expire_stale_orders(now=now)

    product_items = [item for item in (product_items or []) if int(item.get("quantity", 0)) > 0]
    if not product_items and not booking_data:
        raise OrderDomainError("Debes incluir productos o una hora a reservar para crear la orden.")
    if product_items and booking_data:
        raise OrderDomainError(
            "El agendamiento de sesiones y el carrito de la tienda se procesan y pagan por separado."
        )

    hold_minutes = getattr(settings, "BOOKING_HOLD_MINUTES", 15)
    expires_at = now + timedelta(minutes=hold_minutes)

    # 1. Validar y bloquear filas de productos solicitados
    locked_products: dict[int, Product] = {}
    if product_items:
        requested_ids = sorted({int(item["product_id"]) for item in product_items})
        for prod in Product.objects.select_for_update().filter(id__in=requested_ids):
            locked_products[prod.id] = prod

        for item in product_items:
            pid = int(item["product_id"])
            qty = int(item["quantity"])
            prod = locked_products.get(pid)
            if not prod or not prod.is_active:
                raise OutOfStockError("Uno de los productos seleccionados ya no está disponible.")
            if prod.stock < qty:
                raise OutOfStockError(
                    f"Stock insuficiente para «{prod.name}» (disponible: {prod.stock})."
                )

    # 2. Validar disponibilidad horaria y crear cita en PENDING_PAYMENT
    created_appointment: Appointment | None = None
    if booking_data:
        try:
            service = Service.objects.select_for_update().get(
                pk=int(booking_data["service_id"]),
                is_active=True,
            )
        except Service.DoesNotExist as exc:
            raise SlotUnavailableError("El servicio seleccionado no se encuentra activo.") from exc

        target_date: date = booking_data["date"]
        start_time: time = booking_data["start_time"]

        # Bloquear citas existentes en esa fecha para evitar condición de carrera
        list(Appointment.objects.select_for_update().filter(date=target_date))

        if not is_slot_available(service, target_date, start_time, now=now):
            raise SlotUnavailableError(
                "El bloque horario elegido acaba de ocuparse. Por favor elige otra hora disponible."
            )

        appt_notes = (booking_data.get("notes") or notes or "").strip()
        created_appointment = Appointment.objects.create(
            service=service,
            date=target_date,
            start_time=start_time,
            buffer_minutes=service.buffer_minutes,
            price_snapshot=service.price,
            customer_name=customer_name.strip(),
            customer_email=customer_email.strip(),
            customer_phone=customer_phone.strip(),
            notes=appt_notes,
            status=Appointment.Status.PENDING_PAYMENT,
            expires_at=expires_at,
        )

    # 3. Crear Orden y sus OrderItems
    order = Order.objects.create(
        customer_name=customer_name.strip(),
        customer_email=customer_email.strip(),
        customer_phone=customer_phone.strip(),
        shipping_address=shipping_address.strip(),
        notes=notes.strip(),
        status=Order.Status.PENDING,
        fulfillment_status=(
            Order.FulfillmentStatus.PENDING_FULFILLMENT if product_items else ""
        ),
        has_products=bool(product_items),
        has_appointments=bool(created_appointment),
        expires_at=expires_at,
    )

    for item in product_items:
        prod = locked_products[int(item["product_id"])]
        qty = int(item["quantity"])
        OrderItem.objects.create(
            order=order,
            item_type=OrderItem.ItemType.PRODUCT,
            product=prod,
            title=prod.name,
            unit_price=prod.price,
            quantity=qty,
            subtotal=prod.price * qty,
        )

    if created_appointment:
        appt_title = (
            f"{created_appointment.service.name} · "
            f"{created_appointment.date.strftime('%d/%m/%Y')} "
            f"{created_appointment.start_time.strftime('%H:%M')}"
        )
        OrderItem.objects.create(
            order=order,
            item_type=OrderItem.ItemType.APPOINTMENT,
            appointment=created_appointment,
            title=appt_title,
            unit_price=created_appointment.price_snapshot,
            quantity=1,
            subtotal=created_appointment.price_snapshot,
        )

    order.recalculate_totals(save=True)
    return order


@transaction.atomic
def confirm_order_payment(
    order_id: int,
    *,
    provider: str = "mock",
    payment_reference: str = "",
    now=None,
) -> Order:
    """
    Confirma el pago de una orden de forma idempotente:
    - Descuenta stock de productos vendidos.
    - Cambia el agendamiento asociado a `CONFIRMED`.
    - Marca la orden como `PAID`.
    """
    now = now or timezone.now()
    order = Order.objects.select_for_update().get(pk=order_id)

    if order.status == Order.Status.PAID:
        return order

    if order.status in (Order.Status.CANCELLED, Order.Status.EXPIRED):
        raise OrderPaymentError("No es posible confirmar el pago de una orden cancelada o expirada.")

    items = list(order.items.select_related("product", "appointment", "appointment__service"))

    # 1. Descontar stock de productos si aún no se descontó
    if not order.stock_deducted:
        product_items = [i for i in items if i.item_type == OrderItem.ItemType.PRODUCT and i.product_id]
        if product_items:
            prod_ids = sorted({i.product_id for i in product_items})
            locked_products = {
                p.id: p for p in Product.objects.select_for_update().filter(id__in=prod_ids)
            }
            for item in product_items:
                prod = locked_products.get(item.product_id)
                if not prod or prod.stock < item.quantity:
                    nombre = prod.name if prod else item.title
                    raise OutOfStockError(f"Stock insuficiente al confirmar pago de «{nombre}».")
            for item in product_items:
                prod = locked_products[item.product_id]
                prod.stock -= item.quantity
                prod.save(update_fields=["stock", "updated_at"])
        order.stock_deducted = True

    # 2. Confirmar agendamientos asociados verificando ausencia de conflicto
    appt_items = [i for i in items if i.item_type == OrderItem.ItemType.APPOINTMENT and i.appointment_id]
    for item in appt_items:
        appt = Appointment.objects.select_for_update().select_related("service").get(pk=item.appointment_id)
        if appt.status == Appointment.Status.CANCELLED:
            raise SlotUnavailableError("La reserva asociada había expirado o fue cancelada.")

        # Si el hold temporal había vencido recién, verificamos que nadie más haya ocupado el bloque
        if appt.expires_at and appt.expires_at <= now:
            if not is_slot_available(
                appt.service,
                appt.date,
                appt.start_time,
                now=now,
                exclude_appointment_id=appt.id,
            ):
                raise SlotUnavailableError(
                    "La reserva expiró antes del pago y el horario fue tomado por otro cliente."
                )

        if appt.status == Appointment.Status.PENDING_PAYMENT:
            appt.status = Appointment.Status.CONFIRMED
            appt.expires_at = None
            appt.save(update_fields=["status", "expires_at", "updated_at"])

    order.status = Order.Status.PAID
    order.payment_provider = provider
    if payment_reference:
        order.payment_reference = payment_reference
    order.paid_at = now
    order.expires_at = None
    order.save(
        update_fields=[
            "status",
            "stock_deducted",
            "payment_provider",
            "payment_reference",
            "paid_at",
            "expires_at",
            "updated_at",
        ]
    )
    return order


@transaction.atomic
def cancel_order(order_id: int, *, mark_expired: bool = False, now=None) -> Order:
    """
    Cancela una orden (o la marca expirada):
    - Si ya había descontado stock, lo repone automáticamente.
    - Cancela cualquier cita asociada (`PENDING_PAYMENT` o `CONFIRMED`), liberando el horario.
    """
    now = now or timezone.now()
    order = Order.objects.select_for_update().get(pk=order_id)

    if order.status in (Order.Status.CANCELLED, Order.Status.EXPIRED):
        return order

    items = list(order.items.all())

    if order.stock_deducted:
        product_items = [i for i in items if i.item_type == OrderItem.ItemType.PRODUCT and i.product_id]
        if product_items:
            prod_ids = sorted({i.product_id for i in product_items})
            locked_products = {
                p.id: p for p in Product.objects.select_for_update().filter(id__in=prod_ids)
            }
            for item in product_items:
                prod = locked_products.get(item.product_id)
                if prod:
                    prod.stock += item.quantity
                    prod.save(update_fields=["stock", "updated_at"])
        order.stock_deducted = False

    for item in items:
        if item.item_type == OrderItem.ItemType.APPOINTMENT and item.appointment_id:
            appt = Appointment.objects.select_for_update().get(pk=item.appointment_id)
            if appt.status in (Appointment.Status.PENDING_PAYMENT, Appointment.Status.CONFIRMED):
                appt.status = Appointment.Status.CANCELLED
                appt.expires_at = None
                appt.save(update_fields=["status", "expires_at", "updated_at"])

    order.status = Order.Status.EXPIRED if mark_expired else Order.Status.CANCELLED
    order.expires_at = None
    order.save(update_fields=["status", "stock_deducted", "expires_at", "updated_at"])
    return order

