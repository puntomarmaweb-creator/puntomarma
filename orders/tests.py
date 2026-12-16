from datetime import time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from booking.models import Appointment, Service, WeeklyAvailability
from orders.models import Order
from orders.services import (
    OrderDomainError,
    OutOfStockError,
    SlotUnavailableError,
    cancel_order,
    confirm_order_payment,
    create_order,
)
from shop.models import Product


class SeparatedOrderWorkflowTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name="Aceite Lavanda",
            description="Aceite",
            price=15000,
            stock=5,
            is_active=True,
        )
        self.service = Service.objects.create(
            name="Masaje Descontracturante",
            description="60 min",
            duration_minutes=60,
            buffer_minutes=15,
            price=35000,
            is_active=True,
        )
        today = timezone.localdate()
        days_until_tuesday = (1 - today.weekday()) % 7 or 7
        self.target_date = today + timedelta(days=days_until_tuesday)
        WeeklyAvailability.objects.create(
            weekday=WeeklyAvailability.Weekday.TUESDAY,
            start_time=time(10, 0),
            end_time=time(14, 0),
            is_active=True,
        )

    def test_mixing_products_and_booking_is_rejected(self):
        with self.assertRaises(OrderDomainError):
            create_order(
                customer_name="Claudia Pérez",
                customer_email="claudia@test.cl",
                customer_phone="+56933334444",
                shipping_address="Santiago",
                product_items=[{"product_id": self.product.id, "quantity": 1}],
                booking_data={
                    "service_id": self.service.id,
                    "date": self.target_date,
                    "start_time": time(10, 0),
                },
            )

    def test_booking_requires_payment_and_does_not_touch_store_cart(self):
        # 1. Cliente agrega un producto al carrito de tienda
        self.client.post(
            reverse("shop:cart_add", kwargs={"product_id": self.product.id}),
            {"quantity": 2},
        )

        # 2. Cliente agenda una sesión en /agendar/ (flujo separado)
        resp = self.client.post(
            reverse("booking:page"),
            {
                "service": self.service.id,
                "date": self.target_date.isoformat(),
                "start_time": "10:00",
                "customer_name": "Claudia Pérez",
                "customer_email": "claudia@test.cl",
                "customer_phone": "+56933334444",
                "notes": "Dolor lumbar",
            },
        )
        # Redirige directo a pasarela de pago obligatoria
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/pagos/simulador/", resp["Location"])

        # El carrito de tienda sigue intacto con sus 2 productos y la orden de agenda NO incluye productos
        cart_resp = self.client.get(reverse("shop:cart_detail"))
        self.assertContains(cart_resp, "Aceite Lavanda")

        booking_order = Order.objects.latest("id")
        self.assertTrue(booking_order.has_appointments)
        self.assertFalse(booking_order.has_products)
        self.assertEqual(booking_order.total_amount, 35000)

        appt = Appointment.objects.get(order_items__order=booking_order)
        # Antes del pago NO está confirmada
        self.assertEqual(appt.status, Appointment.Status.PENDING_PAYMENT)

        # Otro cliente no puede tomar las 10:00 durante los 15 min de transacción
        with self.assertRaises(SlotUnavailableError):
            create_order(
                customer_name="Otro Cliente",
                customer_email="otro@test.cl",
                customer_phone="+56900000000",
                booking_data={
                    "service_id": self.service.id,
                    "date": self.target_date,
                    "start_time": time(10, 0),
                },
            )

        # Al aprobar el pago pasa a CONFIRMED
        confirm_order_payment(booking_order.id, provider="flow", payment_reference="F-1")
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)

    def test_product_order_deducts_stock_idempotently_and_restocks_on_cancel(self):
        order = create_order(
            customer_name="Matías",
            customer_email="matias@test.cl",
            customer_phone="+56911112222",
            shipping_address="Providencia 123",
            product_items=[{"product_id": self.product.id, "quantity": 2}],
        )
        self.assertEqual(order.fulfillment_status, Order.FulfillmentStatus.PENDING_FULFILLMENT)

        confirm_order_payment(order.id, provider="mercadopago", payment_reference="MP-1")
        confirm_order_payment(order.id, provider="mercadopago", payment_reference="MP-1")

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

        cancel_order(order.id)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    def test_out_of_stock_raises_error(self):
        with self.assertRaises(OutOfStockError):
            create_order(
                customer_name="Test",
                customer_email="t@test.cl",
                customer_phone="123",
                product_items=[{"product_id": self.product.id, "quantity": 99}],
            )
