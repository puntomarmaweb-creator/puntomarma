"""
Comando `python manage.py seed_demo`:
Puebla la base de datos de forma idempotente con identidad visual y editorial
de Terapias, Bienestar y Ayurveda:
- Cuenta administradora genérica (`admin` / `PuntoMarma2026!`)
- Servicios terapéuticos con láminas botánicas en pergamino y tinta sepia (Pillow)
- Horario semanal base (Lunes a Sábado) + un bloqueo horario de ejemplo
- Productos de tienda en CLP con stock e ilustraciones
- Capítulos de blog ayurvédico (3 publicados + 1 borrador)
- Órdenes de tienda y agendamientos pagados de ejemplo (estrictamente separados)
"""
from datetime import time, timedelta
from io import BytesIO
import math

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw

from blog.models import Post
from booking.models import Appointment, BlockedSlot, Service, WeeklyAvailability
from booking.services import get_available_slots
from orders.models import Order
from orders.services import confirm_order_payment, create_order
from shop.models import Product


def _make_demo_image(
    bg_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    motif: str = "botanical",
    width: int = 840,
    height: int = 540,
) -> ContentFile:
    """
    Genera una lámina estilo cuaderno botánico ayurvédico en papel pergamino
    con doble marco fino e ilustración lineal en tinta sepia y oliva seco.
    """
    img = Image.new("RGB", (width, height), color=bg_rgb)
    draw = ImageDraw.Draw(img)

    sepia_line = (148, 123, 96)
    border_outer = (204, 187, 163)
    border_inner = (218, 204, 183)
    ink_dark = (74, 50, 34)

    # Marco doble editorial de manuscrito
    m1, m2 = 22, 30
    draw.rectangle((m1, m1, width - m1, height - m1), outline=border_outer, width=2)
    draw.rectangle((m2, m2, width - m2, height - m2), outline=border_inner, width=1)

    cx, cy = width // 2, height // 2

    # Filete superior e inferior con pequeño rombo central (── ◇ ──)
    for ry in (62, height - 62):
        draw.line((cx - 88, ry, cx - 14, ry), fill=border_outer, width=1)
        draw.line((cx + 14, ry, cx + 88, ry), fill=border_outer, width=1)
        diamond = [(cx, ry - 5), (cx + 5, ry), (cx, ry + 5), (cx - 5, ry)]
        draw.polygon(diamond, outline=sepia_line)

    # Halo circular fino de fondo
    r_halo = 132
    draw.ellipse(
        (cx - r_halo, cy - r_halo, cx + r_halo, cy + r_halo),
        outline=border_outer,
        width=1,
    )
    draw.ellipse(
        (cx - r_halo + 12, cy - r_halo + 12, cx + r_halo - 12, cy + r_halo - 12),
        outline=border_inner,
        width=1,
    )

    if motif == "sun_moon":
        # Sol radiante y media luna estilo Ayurveda · 02
        draw.ellipse((cx - 46, cy - 46, cx + 46, cy + 46), outline=sepia_line, width=2)
        for i in range(16):
            ang = (2 * math.pi / 16) * i
            r_in = 54
            r_out = 78 if i % 2 == 0 else 66
            x1 = cx + int(math.cos(ang) * r_in)
            y1 = cy + int(math.sin(ang) * r_in)
            x2 = cx + int(math.cos(ang) * r_out)
            y2 = cy + int(math.sin(ang) * r_out)
            draw.line((x1, y1, x2, y2), fill=accent_rgb, width=2)
        draw.arc((cx + 30, cy - 58, cx + 115, cy + 58), start=110, end=250, fill=ink_dark, width=2)

    elif motif == "lotus":
        # Flor de loto lineal y ondas de agua/tierra
        draw.ellipse((cx - 22, cy - 58, cx + 22, cy + 28), outline=ink_dark, width=2)
        draw.arc((cx - 72, cy - 44, cx + 10, cy + 34), start=140, end=340, fill=sepia_line, width=2)
        draw.arc((cx - 10, cy - 44, cx + 72, cy + 34), start=200, end=40, fill=sepia_line, width=2)
        draw.line((cx - 86, cy + 44, cx + 86, cy + 44), fill=accent_rgb, width=2)
        draw.line((cx - 56, cy + 56, cx + 56, cy + 56), fill=border_outer, width=2)

    elif motif == "vessel":
        # Cuenco de oleación tibia y rama herbal
        draw.chord((cx - 74, cy - 28, cx + 74, cy + 62), start=0, end=180, outline=ink_dark, width=2)
        draw.ellipse((cx - 74, cy + 6, cx + 74, cy + 26), outline=sepia_line, width=2)
        # Vapor suave / aroma
        draw.arc((cx - 24, cy - 68, cx + 4, cy - 10), start=120, end=260, fill=accent_rgb, width=2)
        draw.arc((cx + 4, cy - 76, cx + 32, cy - 14), start=290, end=80, fill=accent_rgb, width=2)

    else:
        # Rama botánica de herbario con hojas en oliva seco y sepia
        draw.arc((cx - 110, cy - 95, cx + 90, cy + 135), start=240, end=30, fill=ink_dark, width=2)
        leaf_centers = [(-22, 46, -1), (18, 22, 1), (-8, -8, -1), (26, -34, 1), (4, -64, -1)]
        for dx, dy, side in leaf_centers:
            lx, ly = cx + dx, cy + dy
            w_leaf, h_leaf = 26, 13
            offset = side * 22
            bbox = (
                min(lx, lx + offset) - w_leaf // 2,
                ly - h_leaf,
                max(lx, lx + offset) + w_leaf // 2,
                ly + h_leaf,
            )
            draw.ellipse(bbox, fill=accent_rgb, outline=ink_dark, width=1)

    buffer = BytesIO()
    img.save(buffer, format="JPEG", quality=90)
    return ContentFile(buffer.getvalue())


class Command(BaseCommand):
    help = "Carga datos de demostración completos e idempotentes para Punto Marma."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-orders",
            action="store_true",
            help="Reemplaza las órdenes y agendamientos de ejemplo con datos separados limpios.",
        )
        parser.add_argument(
            "--refresh-visuals",
            action="store_true",
            help="Regenera todas las láminas ilustradas en estilo pergamino ayurvédico y actualiza textos.",
        )

    def handle(self, *args, **options):
        User = get_user_model()
        refresh_visuals = bool(options.get("refresh_visuals"))

        # 1. Cuenta Administradora Genérica
        admin_user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "contacto@espaciobienestar.cl",
                "first_name": "Equipo",
                "last_name": "Terapéutico",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin_user.set_password("PuntoMarma2026!")
            admin_user.save()
            self.stdout.write(self.style.SUCCESS("✔ Cuenta administradora creada (admin / PuntoMarma2026!)"))
        else:
            updated_fields = []
            if not admin_user.is_staff:
                admin_user.is_staff = True
                updated_fields.append("is_staff")
            if admin_user.first_name != "Equipo" or admin_user.last_name != "Terapéutico":
                admin_user.first_name = "Equipo"
                admin_user.last_name = "Terapéutico"
                updated_fields.extend(["first_name", "last_name"])
            if updated_fields:
                admin_user.save(update_fields=updated_fields)
            self.stdout.write("• Cuenta administradora 'admin' verificada.")

        # 2. Servicios terapéuticos (paleta pergamino cálido + trazos sepia/oliva)
        services_data = [
            {
                "slug": "masaje-terapeutico-punto-marma",
                "name": "Masaje Ayurvédico & Puntos Marma",
                "description": (
                    "Sesión integral de oleación tibia herbal y estímulo consciente sobre centros "
                    "vitales Marma para regular el sistema nervioso y devolver arraigo al cuerpo."
                ),
                "duration_minutes": 60,
                "buffer_minutes": 15,
                "price": 36000,
                "is_featured": True,
                "colors": ((243, 236, 223), (124, 136, 102)),
                "motif": "lotus",
            },
            {
                "slug": "masaje-descontracturante-profundo",
                "name": "Masaje Abhyanga & Liberación Miofascial",
                "description": (
                    "Trabajo profundo con aceite medicado tibio en espalda, cuello y zona lumbar "
                    "orientado a soltar tensión acumulada, frío articular y fatiga postural."
                ),
                "duration_minutes": 60,
                "buffer_minutes": 15,
                "price": 38000,
                "is_featured": True,
                "colors": ((240, 231, 216), (176, 146, 116)),
                "motif": "vessel",
            },
            {
                "slug": "ritual-restaurativo-90-min",
                "name": "Evaluación de Prakriti & Ritual Restaurativo",
                "description": (
                    "Encuentro extendido de 90 minutos con lectura orientativa de constitución "
                    "(Vata, Pitta, Kapha), oleación corporal completa y compresas tibias de semillas."
                ),
                "duration_minutes": 90,
                "buffer_minutes": 20,
                "price": 52000,
                "is_featured": True,
                "colors": ((244, 238, 226), (158, 132, 104)),
                "motif": "sun_moon",
            },
            {
                "slug": "masaje-craneal-cervical-express",
                "name": "Shiroabhyanga · Masaje Craneocervical",
                "description": (
                    "Terapia focalizada en cuero cabelludo, sienes, mandíbula y cervicales para "
                    "aquietar el exceso de movimiento mental (Vata), bruxismo e insomnio."
                ),
                "duration_minutes": 45,
                "buffer_minutes": 15,
                "price": 27000,
                "is_featured": False,
                "colors": ((239, 232, 219), (132, 142, 112)),
                "motif": "botanical",
            },
        ]

        services: list[Service] = []
        for item in services_data:
            bg, accent = item["colors"]
            svc, svc_created = Service.objects.update_or_create(
                slug=item["slug"],
                defaults={
                    "name": item["name"],
                    "description": item["description"],
                    "duration_minutes": item["duration_minutes"],
                    "buffer_minutes": item["buffer_minutes"],
                    "price": item["price"],
                    "is_active": True,
                    "is_featured": item["is_featured"],
                },
            )
            if svc_created or refresh_visuals or not svc.image:
                svc.image.save(
                    f"{svc.slug}.jpg",
                    _make_demo_image(bg, accent, motif=item["motif"]),
                    save=True,
                )
            services.append(svc)
        self.stdout.write(self.style.SUCCESS(f"✔ {len(services)} servicios terapéuticos configurados."))

        # 3. Horario semanal base (Lunes a Viernes mañana y tarde + Sábado mañana)
        if not WeeklyAvailability.objects.exists():
            for weekday in range(0, 5):
                WeeklyAvailability.objects.create(
                    weekday=weekday,
                    start_time=time(9, 30),
                    end_time=time(13, 30),
                    is_active=True,
                )
                WeeklyAvailability.objects.create(
                    weekday=weekday,
                    start_time=time(15, 0),
                    end_time=time(19, 30),
                    is_active=True,
                )
            WeeklyAvailability.objects.create(
                weekday=WeeklyAvailability.Weekday.SATURDAY,
                start_time=time(10, 0),
                end_time=time(14, 0),
                is_active=True,
            )
            self.stdout.write(self.style.SUCCESS("✔ Horario semanal base creado (Lunes a Sábado)."))

        today = timezone.localdate()
        block_date = today + timedelta(days=5)
        BlockedSlot.objects.get_or_create(
            start_date=block_date,
            end_date=block_date,
            is_full_day=False,
            start_time=time(15, 0),
            end_time=time(17, 0),
            defaults={"reason": "Capacitación interna del equipo"},
        )

        # 4. Productos de Tienda
        products_data = [
            {
                "slug": "aceite-corporal-abhyanga-sesamo-lavanda",
                "name": "Aceite de Oleación Abhyanga Sésamo & Lavanda (120 ml)",
                "description": (
                    "Aceite de sésamo primera presión en frío macerado con lavanda andina. "
                    "Nutre tejidos secos y devuelve calor y sostén al dosha Vata antes del descanso."
                ),
                "price": 16900,
                "stock": 14,
                "is_featured": True,
                "colors": ((243, 236, 223), (175, 146, 112)),
                "motif": "vessel",
            },
            {
                "slug": "guatero-terapeutico-semillas-hierbas",
                "name": "Guatero Herbal Cervical de Semillas y Manzanilla",
                "description": (
                    "Confeccionado en lino crudo relleno con trigo seleccionado, flores de manzanilla "
                    "y romero orgánico para aplicar calor seco reconfortante."
                ),
                "price": 19500,
                "stock": 9,
                "is_featured": True,
                "colors": ((240, 234, 221), (126, 138, 104)),
                "motif": "botanical",
            },
            {
                "slug": "balsamo-descontracturante-arnica-eucalipto",
                "name": "Ungüento Botánico de Árnica y Eucalipto (60 g)",
                "description": (
                    "Preparado artesanal en cera vegetal con macerado de árnica montana y eucalipto "
                    "para masajear articulaciones y zonas con tensión muscular."
                ),
                "price": 13900,
                "stock": 3,
                "is_featured": True,
                "colors": ((242, 233, 219), (166, 116, 94)),
                "motif": "lotus",
            },
            {
                "slug": "bruma-almohada-cedro-bergamota",
                "name": "Hidrolato de Calma Cedro & Azahar (100 ml)",
                "description": (
                    "Bruma botánica pura libre de fragancias sintéticas para acompañar tu rutina "
                    "nocturna, respiración consciente o espacio de lectura."
                ),
                "price": 12500,
                "stock": 12,
                "is_featured": True,
                "colors": ((244, 239, 228), (154, 136, 112)),
                "motif": "sun_moon",
            },
            {
                "slug": "sales-bano-minerales-cordillera",
                "name": "Sales de Inmersión Minerales & Caléndula (350 g)",
                "description": (
                    "Sales ricas en magnesio con pétalos de caléndula agroecológica para baños "
                    "tibios de pies al cerrar jornadas intensas."
                ),
                "price": 11900,
                "stock": 8,
                "is_featured": False,
                "colors": ((241, 235, 222), (182, 152, 114)),
                "motif": "vessel",
            },
        ]

        products: list[Product] = []
        for item in products_data:
            bg, accent = item["colors"]
            prod, prod_created = Product.objects.update_or_create(
                slug=item["slug"],
                defaults={
                    "name": item["name"],
                    "description": item["description"],
                    "price": item["price"],
                    "stock": item["stock"],
                    "is_active": True,
                    "is_featured": item["is_featured"],
                },
            )
            if prod_created or refresh_visuals or not prod.image:
                prod.image.save(
                    f"{prod.slug}.jpg",
                    _make_demo_image(bg, accent, motif=item["motif"]),
                    save=True,
                )
            products.append(prod)
        self.stdout.write(self.style.SUCCESS(f"✔ {len(products)} productos cargados en tienda."))

        # 5. Capítulos del Cuaderno Ayurveda (3 publicados + 1 borrador, fieles a los videos ref/)
        posts_data = [
            {
                "slug": "que-son-los-puntos-marma-y-como-alivian-el-estres",
                "title": "Ayurveda · 01 — ¿Qué es el Ayurveda y por qué ayuda a entenderte mejor?",
                "excerpt": (
                    "Una medicina ancestral que nos invita a volver a lo esencial: todos somos distintos, "
                    "y aquello que nos equilibra también."
                ),
                "content": (
                    "<h2>Una invitación a volver a lo esencial</h2>"
                    "<p>El Ayurveda parte de una observación simple y profunda: <strong>también somos naturaleza</strong>. "
                    "En cada persona están presentes los cinco elementos —espacio, aire, fuego, agua y tierra— "
                    "combinándose en tres energías vitales: <em>Vata, Pitta y Kapha</em>.</p>"
                    "<blockquote>Reconocer tu propia naturaleza te permite orientar tu alimentación, "
                    "tu rutina, tu descanso y tu cuidado con mayor sentido.</blockquote>"
                    "<p>Desde una mirada terapéutica integrativa y el trabajo sobre puntos Marma, observar tus "
                    "ritmos reales es el primer paso para habitar tu cuerpo con amabilidad.</p>"
                ),
                "status": Post.Status.PUBLISHED,
                "colors": ((243, 237, 224), (122, 134, 98)),
                "motif": "botanical",
            },
            {
                "slug": "tres-pausas-de-dos-minutos-para-aliviar-cuello-y-hombros",
                "title": "Ayurveda · 02 — ¿Qué es tu Prakriti? Conocer tu naturaleza de base",
                "excerpt": (
                    "Tu Prakriti se expresa en tu cuerpo, tu digestión, tu energía, tu sueño y tus ritmos. "
                    "Conocerte orienta tu cuidado cotidiano."
                ),
                "content": (
                    "<h2>Todos tenemos una naturaleza propia</h2>"
                    "<p>En Ayurveda, esa proporción única con la que nacemos se llama <strong>Prakriti</strong>: "
                    "una forma particular de funcionar, sentir, movernos y responder al entorno.</p>"
                    "<p>Comprender tu Prakriti no busca encasillarte, sino entregarte una brújula práctica "
                    "para reconocer qué hábitos te sostienen, qué excesos te desgastan y qué necesita "
                    "equilibrio en cada estación del año.</p>"
                ),
                "status": Post.Status.PUBLISHED,
                "colors": ((241, 234, 220), (168, 138, 108)),
                "motif": "sun_moon",
            },
            {
                "slug": "como-hacer-automasaje-abhyanga-con-aceite-tibio-en-casa",
                "title": "Ayurveda · 04 — Reconociendo Vata: cuando todo se mueve demasiado, volver a tierra",
                "excerpt": (
                    "Móvil, ligero, seco, frío y sutil. Pequeños gestos de calor, alimento nutritivo "
                    "y oleación tibia para devolver sostén cuando afuera todo acelera."
                ),
                "content": (
                    "<h2>La energía del movimiento</h2>"
                    "<p>En la mente, Vata se expresa como creatividad, sensibilidad y rapidez para conectar ideas; "
                    "en el cuerpo, puede dejar huella en piel seca, tendencia al frío y sueño cambiante.</p>"
                    "<h3>Pequeñas formas de volver a tierra</h3>"
                    "<ul>"
                    "<li><strong>Calor y oleación tibia (Abhyanga):</strong> entibiar aceite de sésamo y lavanda antes de la ducha calma el sistema nervioso.</li>"
                    "<li><strong>Horarios regulares:</strong> comer y descansar a horas estables ofrece contención real.</li>"
                    "<li><strong>Alimento cálido y nutritivo:</strong> preparaciones cocidas, suaves y especiadas reconfortan la digestión.</li>"
                    "</ul>"
                ),
                "status": Post.Status.PUBLISHED,
                "colors": ((244, 238, 226), (146, 122, 96)),
                "motif": "vessel",
            },
            {
                "slug": "beneficios-del-drenaje-y-descanso-en-invierno",
                "title": "Borrador: Ayurveda · 05 — Reconociendo Pitta, la energía de la transformación",
                "excerpt": "Capítulo en preparación sobre el fuego digestivo (Agni), claridad y pausas refrescantes.",
                "content": "<p>Borrador editable desde el visor en vivo de <strong>/mi-panel/blog/</strong>.</p>",
                "status": Post.Status.DRAFT,
                "colors": ((240, 233, 219), (164, 112, 88)),
                "motif": "lotus",
            },
        ]

        for item in posts_data:
            bg, accent = item["colors"]
            post, post_created = Post.objects.update_or_create(
                slug=item["slug"],
                defaults={
                    "title": item["title"],
                    "excerpt": item["excerpt"],
                    "content": item["content"],
                    "status": item["status"],
                },
            )
            if post_created or refresh_visuals or not post.cover_image:
                post.cover_image.save(
                    f"{post.slug}.jpg",
                    _make_demo_image(bg, accent, motif=item["motif"]),
                    save=True,
                )
        self.stdout.write(self.style.SUCCESS("✔ 4 capítulos de blog cargados (3 publicados y 1 borrador)."))

        # 6. Órdenes y agendamientos de ejemplo (estrictamente separados: agenda pagada vs tienda)
        if options.get("reset_orders"):
            Order.objects.all().delete()
            Appointment.objects.all().delete()

        if not Order.objects.exists():
            candidate_dates = []
            for offset in range(1, 10):
                d = today + timedelta(days=offset)
                slots = get_available_slots(services[0], d)
                if len(slots) >= 2:
                    candidate_dates.append((d, slots))
                if len(candidate_dates) >= 2:
                    break

            if candidate_dates:
                d1, slots1 = candidate_dates[0]
                order1 = create_order(
                    customer_name="Valentina Soto",
                    customer_email="valentina.soto@ejemplo.cl",
                    customer_phone="+56 9 9123 4567",
                    notes="Tensión cervical por teletrabajo.",
                    booking_data={
                        "service_id": services[0].id,
                        "date": d1,
                        "start_time": slots1[0].start_time,
                        "notes": "Tensión cervical por teletrabajo.",
                    },
                )
                confirm_order_payment(order1.id, provider="flow", payment_reference="FLOW-88412")

            order2 = create_order(
                customer_name="Matías Fernández",
                customer_email="matias.f@ejemplo.cl",
                customer_phone="+56 9 8456 7890",
                shipping_address="Av. Providencia 1850, Depto 604, Providencia, Santiago",
                product_items=[
                    {"product_id": products[1].id, "quantity": 1},
                    {"product_id": products[3].id, "quantity": 2},
                ],
            )
            order2 = confirm_order_payment(
                order2.id,
                provider="mercadopago",
                payment_reference="MP-993014",
            )
            order2.fulfillment_status = Order.FulfillmentStatus.PREPARING
            order2.save(update_fields=["fulfillment_status"])

            if len(candidate_dates) >= 2:
                d2, slots2 = candidate_dates[1]
                order3 = create_order(
                    customer_name="Francisca Morales",
                    customer_email="fran.morales@ejemplo.cl",
                    customer_phone="+56 9 7788 1122",
                    notes="Prefiere presión media.",
                    booking_data={
                        "service_id": services[1].id,
                        "date": d2,
                        "start_time": slots2[0].start_time,
                        "notes": "Prefiere presión media.",
                    },
                )
                confirm_order_payment(order3.id, provider="flow", payment_reference="FLOW-88499")

            self.stdout.write(
                self.style.SUCCESS(
                    f"✔ {Order.objects.count()} órdenes y {Appointment.objects.count()} agendamientos pagados creados."
                )
            )

        self.stdout.write(
            self.style.SUCCESS(
                "\nDemo lista. Accede a /mi-panel/ con usuario 'admin' y clave 'PuntoMarma2026!'."
            )
        )
