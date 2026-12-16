"""
Comando `python manage.py seed_demo`:
Puebla la base de datos de forma idempotente con:
- Usuaria administradora (`admin` / `PuntoMarma2026!`)
- Servicios terapéuticos con imágenes suaves generadas con Pillow
- Horario semanal base (Lunes a Sábado) + un bloqueo horario de ejemplo
- Productos de tienda en CLP con stock e imágenes
- Artículos de blog (publicados y borrador)
- Órdenes/ventas y agendamientos de ejemplo
"""
from datetime import time, timedelta
from io import BytesIO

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
    width: int = 800,
    height: int = 520,
) -> ContentFile:
    """Genera una ilustración minimalista suave en JPEG usando Pillow."""
    img = Image.new("RGB", (width, height), color=bg_rgb)
    draw = ImageDraw.Draw(img)

    # Círculos orgánicos decorativos estilo botánico/terapéutico
    r1 = min(width, height) // 3
    cx, cy = width // 2, height // 2
    draw.ellipse(
        (cx - r1 - 60, cy - r1, cx + r1 - 60, cy + r1),
        fill=accent_rgb,
    )
    soft_light = tuple(min(255, c + 24) for c in bg_rgb)
    draw.ellipse(
        (cx - r1 // 2 + 50, cy - r1 // 2 - 20, cx + r1 + 30, cy + r1 - 10),
        outline=soft_light,
        width=6,
    )

    buffer = BytesIO()
    img.save(buffer, format="JPEG", quality=86)
    return ContentFile(buffer.getvalue())


class Command(BaseCommand):
    help = "Carga datos de demostración completos e idempotentes para Punto Marma."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-orders",
            action="store_true",
            help="Reemplaza las órdenes y agendamientos de ejemplo con datos separados limpios.",
        )

    def handle(self, *args, **options):
        User = get_user_model()

        # 1. Usuaria Administradora
        admin_user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@puntomarma.cl",
                "first_name": "Camila",
                "last_name": "Terapeuta",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin_user.set_password("PuntoMarma2026!")
            admin_user.save()
            self.stdout.write(self.style.SUCCESS("✔ Usuaria administradora creada (admin / PuntoMarma2026!)"))
        else:
            if not admin_user.is_staff:
                admin_user.is_staff = True
                admin_user.save(update_fields=["is_staff"])
            self.stdout.write("• Usuaria administradora 'admin' ya existía.")

        # 2. Servicios terapéuticos
        services_data = [
            {
                "slug": "masaje-terapeutico-punto-marma",
                "name": "Masaje Terapéutico Punto Marma",
                "description": (
                    "Sesión integral que combina presión consciente sobre puntos energéticos Marma, "
                    "maniobras lentas con aceite tibio herbal y liberación de tensiones profundas."
                ),
                "duration_minutes": 60,
                "buffer_minutes": 15,
                "price": 36000,
                "is_featured": True,
                "colors": ((225, 236, 230), (171, 198, 184)),
            },
            {
                "slug": "masaje-descontracturante-profundo",
                "name": "Masaje Descontracturante Profundo",
                "description": (
                    "Trabajo focalizado en espalda, cuello, hombros y zona lumbar mediante liberación "
                    "miofascial para aliviar sobrecarga postural y estrés muscular acumulado."
                ),
                "duration_minutes": 60,
                "buffer_minutes": 15,
                "price": 38000,
                "is_featured": True,
                "colors": ((242, 231, 223), (206, 152, 128)),
            },
            {
                "slug": "ritual-restaurativo-90-min",
                "name": "Ritual Restaurativo Cuerpo Completo",
                "description": (
                    "Experiencia extendida de 90 minutos que integra masaje corporal completo, "
                    "compresas tibias de semillas y masaje craneocervical para un descanso reparador."
                ),
                "duration_minutes": 90,
                "buffer_minutes": 20,
                "price": 52000,
                "is_featured": True,
                "colors": ((236, 231, 219), (185, 169, 141)),
            },
            {
                "slug": "masaje-craneal-cervical-express",
                "name": "Masaje Craneocervical & Bruxismo",
                "description": (
                    "Terapia específica para mandíbula, sienes, cuero cabelludo y cervicales, ideal "
                    "para cefaleas tensionales, bruxismo y fatiga frente a pantallas."
                ),
                "duration_minutes": 45,
                "buffer_minutes": 15,
                "price": 27000,
                "is_featured": False,
                "colors": ((228, 237, 243), (159, 185, 204)),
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
            if svc_created or not svc.image:
                svc.image.save(f"{svc.slug}.jpg", _make_demo_image(bg, accent), save=True)
            services.append(svc)
        self.stdout.write(self.style.SUCCESS(f"✔ {len(services)} servicios terapéuticos configurados."))

        # 3. Horario semanal base (Lunes a Viernes mañana y tarde + Sábado mañana)
        if not WeeklyAvailability.objects.exists():
            for weekday in range(0, 5):  # Lunes a Viernes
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
            defaults={"reason": "Capacitación clínica vespertina"},
        )

        # 4. Productos de tienda
        products_data = [
            {
                "slug": "aceite-corporal-abhyanga-sesamo-lavanda",
                "name": "Aceite Corporal Abhyanga Sésamo & Lavanda (120 ml)",
                "description": (
                    "Mezcla nutritiva de aceite de sésamo primera presión en frío con aceite esencial "
                    "puro de lavanda andina. Ideal para automasaje tibio antes de dormir."
                ),
                "price": 16900,
                "stock": 14,
                "is_featured": True,
                "colors": ((243, 235, 222), (195, 160, 118)),
            },
            {
                "slug": "guatero-terapeutico-semillas-hierbas",
                "name": "Guatero Terapéutico Cervical de Semillas y Hierbas",
                "description": (
                    "Confeccionado en lino natural relleno con trigo seleccionado, flores de manzanilla "
                    "y romero orgánico. Uso en calor (microondas) o frío."
                ),
                "price": 19500,
                "stock": 9,
                "is_featured": True,
                "colors": ((230, 238, 229), (141, 174, 148)),
            },
            {
                "slug": "balsamo-descontracturante-arnica-eucalipto",
                "name": "Bálsamo Descontracturante de Árnica y Eucalipto (60 g)",
                "description": (
                    "Ungüento concentrado de rápida absorción formulado con macerado de árnica, "
                    "cera vegetal y eucalipto globulus para aliviar zonas sobrecargadas."
                ),
                "price": 13900,
                "stock": 3,
                "is_featured": True,
                "colors": ((244, 229, 221), (196, 128, 102)),
            },
            {
                "slug": "bruma-almohada-cedro-bergamota",
                "name": "Bruma de Descanso Cedro & Bergamota (100 ml)",
                "description": (
                    "Aromaterapia suave para ropa de cama o espacio de meditación, elaborada con "
                    "hidrolatos botánicos chilenos libres de fragancias sintéticas."
                ),
                "price": 12500,
                "stock": 12,
                "is_featured": True,
                "colors": ((228, 234, 241), (154, 176, 198)),
            },
            {
                "slug": "sales-bano-minerales-cordillera",
                "name": "Sales de Baño Minerales & Caléndula (350 g)",
                "description": (
                    "Sales ricas en magnesio con pétalos de caléndula agroecológica para baños "
                    "de inmersión o pediluvios relajantes al final del día."
                ),
                "price": 11900,
                "stock": 8,
                "is_featured": False,
                "colors": ((246, 239, 225), (212, 181, 125)),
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
            if prod_created or not prod.image:
                prod.image.save(f"{prod.slug}.jpg", _make_demo_image(bg, accent), save=True)
            products.append(prod)
        self.stdout.write(self.style.SUCCESS(f"✔ {len(products)} productos cargados en tienda."))

        # 5. Artículos de Blog (3 publicados + 1 borrador)
        posts_data = [
            {
                "slug": "que-son-los-puntos-marma-y-como-alivian-el-estres",
                "title": "¿Qué son los puntos Marma y cómo ayudan a regular el sistema nervioso?",
                "excerpt": (
                    "Conoce el origen de la terapia Marma y por qué el estímulo sutil de centros "
                    "vitales favorece un descanso profundo y duradero."
                ),
                "content": (
                    "En la tradición ayurvédica, los puntos Marma son intersecciones anatómicas y "
                    "energéticas donde convergen músculos, vasos, ligamentos y fascias.\n\n"
                    "A diferencia de un masaje únicamente mecánico, trabajar estos puntos con ritmo "
                    "pausado y aceite tibio envía señales claras de seguridad al sistema nervioso "
                    "parasimpático, disminuyendo el cortisol y mejorando la calidad del sueño.\n\n"
                    "Te recomendamos hidratarte bien después de tu sesión y evitar actividades "
                    "exigentes durante las dos horas posteriores para integrar todos sus beneficios."
                ),
                "status": Post.Status.PUBLISHED,
                "colors": ((223, 236, 229), (132, 169, 152)),
            },
            {
                "slug": "tres-pausas-de-dos-minutos-para-aliviar-cuello-y-hombros",
                "title": "3 pausas conscientes de 2 minutos para aliviar cuello y hombros en el trabajo",
                "excerpt": (
                    "Pequeños gestos de movilidad escapular y respiración diafragmática que evitan "
                    "llegar al viernes con contracturas cervicales."
                ),
                "content": (
                    "Pasar largas jornadas frente al computador tiende a elevar los hombros y adelantar "
                    "la cabeza sin que lo notemos.\n\n"
                    "1. Exhalación larga: inhala en 4 tiempos y exhala suavemente en 6 tiempos dejando "
                    "caer el peso de los codos.\n\n"
                    "2. Círculos escapulares lentos: lleva los hombros hacia atrás y abajo cinco veces "
                    "sintiendo el espacio entre orejas y clavículas.\n\n"
                    "3. Calor localizado al final del día: aplicar un guatero tibio de semillas durante "
                    "10 minutos devuelve elasticidad al tejido antes de dormir."
                ),
                "status": Post.Status.PUBLISHED,
                "colors": ((243, 232, 224), (194, 139, 114)),
            },
            {
                "slug": "como-hacer-automasaje-abhyanga-con-aceite-tibio-en-casa",
                "title": "Guía sencilla de automasaje Abhyanga con aceite tibio en casa",
                "excerpt": (
                    "Cinco minutos antes de la ducha pueden transformar la hidratación de tu piel "
                    "y la sensación de arraigo corporal."
                ),
                "content": (
                    "El automasaje con aceite tibio (Abhyanga) es uno de los hábitos más nobles "
                    "de autocuidado cotidiano.\n\n"
                    "Entibia una pequeña cantidad de aceite de sésamo y lavanda frotando tus palmas. "
                    "Realiza movimientos largos en brazos y piernas, y trazos circulares suaves en "
                    "articulaciones como hombros, codos, rodillas y tobillos.\n\n"
                    "Luego toma una ducha tibia: el vapor ayuda a que el aceite penetre sin dejar "
                    "sensación pesada, dejando la piel flexible y la mente serena."
                ),
                "status": Post.Status.PUBLISHED,
                "colors": ((238, 233, 219), (183, 163, 126)),
            },
            {
                "slug": "beneficios-del-drenaje-y-descanso-en-invierno",
                "title": "Borrador: Cuidados corporales para transitar los meses fríos",
                "excerpt": "Artículo en preparación sobre infusiones cálidas, calor local y descanso.",
                "content": "Borrador editable desde /mi-panel/blog/ para probar publicación con un clic.",
                "status": Post.Status.DRAFT,
                "colors": ((231, 235, 239), (160, 174, 188)),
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
            if post_created or not post.cover_image:
                post.cover_image.save(f"{post.slug}.jpg", _make_demo_image(bg, accent), save=True)
        self.stdout.write(self.style.SUCCESS("✔ 4 artículos de blog cargados (3 publicados y 1 borrador)."))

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

            # Orden 1: Solo Agendamiento, Pagado y Confirmado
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

            # Orden 2: Solo Productos de Tienda, Pagada y En preparación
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

            # Orden 3: Segundo Agendamiento independiente, Pagado y Confirmado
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

