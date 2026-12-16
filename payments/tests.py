import hashlib
import hmac
import json

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from orders.models import Order
from orders.services import create_order
from shop.models import Product


class PaymentGatewayAndWebhookTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name="Bruma Cedro",
            description="Aromaterapia",
            price=12500,
            stock=4,
            is_active=True,
        )
        self.order = create_order(
            customer_name="Javiera Díaz",
            customer_email="javi@test.cl",
            customer_phone="+56955556666",
            shipping_address="Ñuñoa, Santiago",
            product_items=[{"product_id": self.product.id, "quantity": 1}],
        )

    def test_mock_gateway_approves_payment(self):
        url = reverse("payments:mock_gateway", kwargs={"order_uuid": self.order.uuid})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

        post_resp = self.client.post(url, {"outcome": "APPROVED"})
        self.assertEqual(post_resp.status_code, 302)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)
        self.assertEqual(self.product.stock, 3)

    def test_signed_webhook_confirms_order(self):
        payload = json.dumps(
            {
                "order_uuid": str(self.order.uuid),
                "status": "APPROVED",
                "reference": "MP-777",
            }
        ).encode("utf-8")
        sig = hmac.new(
            settings.PAYMENT_WEBHOOK_SECRET.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).hexdigest()

        url = reverse("payments:webhook", kwargs={"provider": "mercadopago"})
        resp = self.client.post(
            url,
            data=payload,
            content_type="application/json",
            HTTP_X_WEBHOOK_SIGNATURE=sig,
        )
        self.assertEqual(resp.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)
        self.assertEqual(self.order.payment_provider, "mercadopago")

