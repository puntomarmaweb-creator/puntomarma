from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from blog.models import Post
from blog.sanitizers import sanitize_blog_html
from booking.models import Appointment, Service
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
            "panel:guide",
            "panel:post_list",
            "panel:product_list",
            "panel:order_list",
            "panel:appointment_list",
            "panel:schedule",
            "panel:service_list",
        ]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 200, f"Fallo en vista panel {name}")
            self.assertContains(resp, "Guía de uso del panel")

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

        # 3. Ventas: muestra SOLO ventas de productos físicos (nunca masajes) y permite actualizar entrega
        orders_page = self.client.get(reverse("panel:order_list"))
        self.assertContains(orders_page, "Matías Fernández")
        self.assertNotContains(orders_page, "Valentina Soto")

        appts_page = self.client.get(reverse("panel:appointment_list"))
        self.assertContains(appts_page, "Valentina Soto")
        self.assertContains(appts_page, "FLOW-88412")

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

    def test_blog_rich_editor_upload_and_sanitized_media_rendering(self):
        User = get_user_model()
        admin_user = User.objects.get(username="admin")
        self.client.force_login(admin_user)

        # 1. El formulario del editor carga con el visor en vivo y barra multimedia
        create_url = reverse("panel:post_create")
        form_resp = self.client.get(create_url)
        self.assertEqual(form_resp.status_code, 200)
        self.assertContains(form_resp, "Visor en vivo")
        self.assertContains(form_resp, "blog_editor.js")

        # 2. Subir una foto inline al cuerpo del artículo
        buf = BytesIO()
        Image.new("RGB", (320, 200), color=(180, 205, 190)).save(buf, format="JPEG")
        upload_file = SimpleUploadedFile("inline.jpg", buf.getvalue(), content_type="image/jpeg")
        upload_resp = self.client.post(
            reverse("panel:post_upload_image"),
            {"image": upload_file},
        )
        self.assertEqual(upload_resp.status_code, 200)
        uploaded_url = upload_resp.json()["url"]
        self.assertTrue(uploaded_url.startswith("/media/blog/inline/"))

        # 3. Guardar artículo con formato, URL, foto, video YouTube e intento XSS (debe limpiarse)
        rich_html = (
            '<h2>Respiración consciente</h2>'
            '<p>Texto en <strong>negrita</strong> y <a href="https://ejemplo.cl" target="_blank">enlace externo</a>.</p>'
            f'<figure class="blog-figure"><img src="{uploaded_url}" alt="Foto terapia"><figcaption>Aceite tibio</figcaption></figure>'
            '<figure class="blog-figure"><div class="blog-video-embed">'
            '<iframe src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"></iframe>'
            '</div></figure>'
            '<script>alert("xss")</script>'
            '<a href="javascript:alert(1)">malicioso</a>'
            '<iframe src="https://evil.example.com/frame"></iframe>'
        )
        cleaned = sanitize_blog_html(rich_html)
        self.assertNotIn("<script>", cleaned)
        self.assertNotIn("javascript:", cleaned)
        self.assertNotIn("evil.example.com", cleaned)
        self.assertIn("youtube-nocookie.com/embed/dQw4w9WgXcQ", cleaned)

        save_resp = self.client.post(
            create_url,
            {
                "title": "Artículo Multimedia de Prueba",
                "slug": "",
                "excerpt": "Extracto con video y foto.",
                "content": rich_html,
                "status": Post.Status.PUBLISHED,
            },
        )
        self.assertEqual(save_resp.status_code, 302)
        created_post = Post.objects.get(title="Artículo Multimedia de Prueba")
        detail_resp = self.client.get(created_post.get_absolute_url())
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "youtube-nocookie.com/embed/dQw4w9WgXcQ")
        self.assertContains(detail_resp, uploaded_url)
        self.assertNotContains(detail_resp, "<script>alert")

    def test_product_and_service_forms_hide_slug_and_generate_it_automatically(self):
        User = get_user_model()
        admin_user = User.objects.get(username="admin")
        self.client.force_login(admin_user)

        prod_form_resp = self.client.get(reverse("panel:product_create"))
        self.assertEqual(prod_form_resp.status_code, 200)
        self.assertNotContains(prod_form_resp, 'name="slug"')

        svc_form_resp = self.client.get(reverse("panel:service_create"))
        self.assertEqual(svc_form_resp.status_code, 200)
        self.assertNotContains(svc_form_resp, 'name="slug"')

        self.client.post(
            reverse("panel:product_create"),
            {
                "name": "Vela Botánica de Romero",
                "description": "Cera de soya natural",
                "price": 14900,
                "stock": 6,
                "is_active": "on",
            },
        )
        new_prod = Product.objects.get(name="Vela Botánica de Romero")
        self.assertEqual(new_prod.slug, "vela-botanica-de-romero")

        self.client.post(
            reverse("panel:service_create"),
            {
                "name": "Masaje Piedras Calientes",
                "description": "Terapia geotermal",
                "duration_minutes": 75,
                "buffer_minutes": 15,
                "price": 44000,
                "is_active": "on",
            },
        )
        new_svc = Service.objects.get(name="Masaje Piedras Calientes")
        self.assertEqual(new_svc.slug, "masaje-piedras-calientes")

