from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from blog.models import Post
from booking.models import Appointment
from orders.models import Order
from shop.models import Product


class PublicAndPanelIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo")

    def test_public_pages_render_cleanly(self):
        for url in [
            reverse("core:home"),
            reverse("blog:list"),
            reverse("shop:list"),
            reverse("shop:cart_detail"),
            reverse("booking:page"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Fallo en {url}")

        pub_post = Post.objects.published().first()
        self.assertIsNotNone(pub_post)
        self.assertEqual(self.client.get(pub_post.get_absolute_url()).status_code, 200)

        draft_post = Post.objects.drafts().first()
        self.assertIsNotNone(draft_post)
        self.assertEqual(self.client.get(draft_post.get_absolute_url()).status_code, 404)

    def test_panel_requires_staff_permission(self):
        # Anónimo redirige a login de /mi-panel/
        resp = self.client.get(reverse("panel:dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/mi-panel/login/", resp["Location"])

        # Usuario normal sin is_staff recibe 403
        User = get_user_model()
        regular = User.objects.create_user(username="cliente", password="Password123!")
        self.client.force_login(regular)
        resp_forbidden = self.client.get(reverse("panel:dashboard"))
        self.assertEqual(resp_forbidden.status_code, 403)

    def test_panel_operational_actions_work_for_admin(self):
        User = get_user_model()
        admin_user = User.objects.get(username="admin")
        self.client.force_login(admin_user)

        for name in [
            "panel:dashboard",
            "panel:post_list",
            "panel:product_list",
            "panel:order_list",
            "panel:appointment_list",
            "panel:schedule",
            "panel:service_list",
        ]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200, f"Fallo en vista panel {name}")

        # 1. Blog: publicar borrador con toggle
        draft = Post.objects.drafts().first()
        self.client.post(
            reverse("panel:post_toggle_status", kwargs={"pk": draft.pk}),
            HTTP_HX_REQUEST="true",
        )
        draft.refresh_from_db()
        self.assertEqual(draft.status, Post.Status.PUBLISHED)

        # 2. Productos: ajuste rápido de stock (+1)
        prod = Product.objects.first()
        initial_stock = prod.stock
        self.client.post(
            reverse("panel:product_adjust_stock", kwargs={"pk": prod.pk}),
            {"delta": "1"},
            HTTP_HX_REQUEST="true",
        )
        prod.refresh_from_db()
        self.assertEqual(prod.stock, initial_stock + 1)

        # 3. Ventas: actualizar estado de entrega a SHIPPED_OR_DELIVERED
        prod_order = Order.objects.filter(has_products=True, status=Order.Status.PAID).first()
        self.client.post(
            reverse("panel:order_update_fulfillment", kwargs={"pk": prod_order.pk}),
            {"fulfillment_status": Order.FulfillmentStatus.SHIPPED_OR_DELIVERED},
            HTTP_HX_REQUEST="true",
        )
        prod_order.refresh_from_db()
        self.assertEqual(
            prod_order.fulfillment_status,
            Order.FulfillmentStatus.SHIPPED_OR_DELIVERED,
        )

        # 4. Agendamientos: solo muestra citas pagadas (CONFIRMED) por defecto y permite marcar realizada
        confirmed_appt = Appointment.objects.filter(status=Appointment.Status.CONFIRMED).first()
        self.assertIsNotNone(confirmed_appt)
        self.client.post(
            reverse("panel:appointment_change_status", kwargs={"pk": confirmed_appt.pk}),
            {"action": "complete"},
            HTTP_HX_REQUEST="true",
        )
        confirmed_appt.refresh_from_db()
        self.assertEqual(confirmed_appt.status, Appointment.Status.COMPLETED)

