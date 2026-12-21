# Punto Marma — Plataforma Terapéutica, Agendamientos y E-commerce (MVP Chile)

Plataforma web desarrollada en **Python 3.12+ y Django 5.x** para servicios terapéuticos/masajes, blog y tienda de productos de bienestar en Chile (moneda **CLP**, montos enteros sin decimales).

> Documentación detallada de arquitectura, flujos y operación: [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md)

---

## Decisiones Arquitectónicas Clave

1. **Capa visual fija y centralizada en código:**
   - Todo el diseño visual (paleta de colores, tipografías, radios, sombras y grillas) vive centralizado en variables CSS (`:root`) dentro de `static/css/theme.css` y en las plantillas de `templates/`.
   - Cuando se defina el branding definitivo, basta con editar los tokens de `:root` en `static/css/theme.css` sin tocar modelos ni base de datos.
2. **Panel operativo propio (`/mi-panel/`):**
   - Protegido con inicio de sesión y permiso de staff/administradora (`@panel_staff_required`), sin controles de edición visual ni dependencia del `/admin/` de Django para la operación diaria.
   - Cubre exclusivamente tres módulos operativos:
     - **1. Blog (`/mi-panel/blog/`):** Editor enriquecido tipo blog con **visor en vivo lado a lado**, formato de texto (`H2`, `H3`, negrita, cursiva, listas, citas), inserción de enlaces URL, subida o enlace de fotos con pie de imagen e inserción de videos embebidos (YouTube, Vimeo o MP4), además de alternar entre `borrador` y `publicado` o eliminar.
     - **2. Productos y Ventas (`/mi-panel/productos/` y `/mi-panel/ventas/`):** Catálogo con ajuste rápido de stock (`-1` / `+1` o valor directo), activación/desactivación y gestión de ventas/despachos (`PENDING_FULFILLMENT`, `PREPARING`, `SHIPPED_OR_DELIVERED`) o cancelación con reposición automática de stock.
     - **3. Horario Disponible y Agendamientos (`/mi-panel/agendamientos/`, `/mi-panel/horario/` y `/mi-panel/servicios/`):** Franjas semanales recurrentes, bloqueos puntuales por día/rango horario/vacaciones, servicios terapéuticos y listado de citas confirmadas (pagadas) con filtros por fecha/estado, marcación como realizada o cancelación liberando el bloque.
3. **Agendamiento y Carrito de Tienda 100% separados (con pago obligatorio para agendar):**
   - **Agendamiento (`/agendar/`):** Flujo independiente que **no se mezcla** con el carrito de la tienda. El cliente elige terapia, fecha y bloque disponible, ingresa sus datos obligatorios y pasa directo al pago.
   - **Pago obligatorio sí o sí para agendar:** Durante la transacción el bloque se retiene temporalmente por **15 minutos** (`PENDING_PAYMENT`). La cita **solo queda agendada (`CONFIRMED`) cuando el pago es aprobado (`PAID`)**; si el pago se rechaza o expira, el bloque horario se libera automáticamente y no existe confirmación manual sin pago.
   - **Carrito de Tienda (`/tienda/carrito/` -> `/orden/checkout/`):** Exclusivo para productos físicos con validación de stock en tiempo real y descuento idempotente de inventario al confirmarse el pago.

---

## Estructura del Proyecto

```text
puntomarma/
├── config/          # Settings (.env, SQLite/PostgreSQL), URLs raíz, WSGI/ASGI
├── core/            # Portada (/), filtro |clp, context processor y comando seed_demo
├── blog/            # Modelo Post y vistas públicas (/blog/ y /blog/<slug>/)
├── shop/            # Modelo Product, carrito exclusivo de productos y catálogo (/tienda/)
├── booking/         # Modelos Service, WeeklyAvailability, BlockedSlot, Appointment y motor de disponibilidad
├── orders/          # Modelos Order/OrderItem y servicios transaccionales de stock y confirmación de citas
├── payments/        # Pasarela desacoplada (Mock desarrollo, Mercado Pago Chile, Flow.cl + Webhooks HMAC)
├── panel/           # Panel administrativo propio (/mi-panel/) para las 3 áreas operativas
├── static/          # Tema visual centralizado (css/theme.css) e interactividad ligera (js/app.js)
└── templates/       # Plantillas HTML5 semánticas públicas y de /mi-panel/
```

---

## Puesta en Marcha Local

```bash
# 1. Crear y activar entorno virtual (si aún no existe) e instalar dependencias
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Ejecutar migraciones
python manage.py migrate

# 3. Cargar datos de demostración idempotentes (servicios, horario, productos, blog y órdenes)
python manage.py seed_demo

# (Opcional) Regenerar únicamente las órdenes y citas de ejemplo limpias
python manage.py seed_demo --reset-orders

# 4. Iniciar servidor de desarrollo
python manage.py runserver
```

### Rutas y Credenciales Demo
- **Inicio público:** `http://127.0.0.1:8000/`
- **Agendar sesión (pago obligatorio):** `http://127.0.0.1:8000/agendar/`
- **Tienda de productos:** `http://127.0.0.1:8000/tienda/`
- **Carrito de tienda:** `http://127.0.0.1:8000/tienda/carrito/`
- **Blog:** `http://127.0.0.1:8000/blog/`
- **Panel administrativo propio:** `http://127.0.0.1:8000/mi-panel/`
  - **Usuaria:** `admin`
  - **Contraseña:** `PuntoMarma2026!`

---

## Pagos (Modo Desarrollo vs Producción Chile)
- En desarrollo (`MOCK_PAYMENT=True` por defecto), todo pago redirige a `/pagos/simulador/<order_uuid>/`, donde puedes simular:
  - **Pago Aprobado (`APPROVED`):** Marca la orden `PAID` y confirma la cita (`CONFIRMED`) o descuenta stock de productos.
  - **Pago en Espera (`PENDING`):** Mantiene la cita **sin agendar** dentro de la ventana de 15 minutos.
  - **Pago Rechazado (`REJECTED`):** Cancela la orden y libera de inmediato el bloque horario.
- En producción (`MOCK_PAYMENT=False`), configura `PAYMENT_PROVIDER=mercadopago` o `PAYMENT_PROVIDER=flow` junto a sus llaves y `PAYMENT_WEBHOOK_SECRET` en `.env` (ver `.env.example`). El endpoint receptor de notificaciones es `/pagos/webhook/<provider>/`.

---

## Pruebas Automatizadas

```bash
.venv/bin/python manage.py test -v 2
```

---

## Despliegue Rápido de Muestra en Render (Plan Gratuito)

El proyecto incluye `render.yaml`, `build.sh`, `start.sh` y `WhiteNoise` listos para desplegar una versión demo gratuita conectada a GitHub:

### Opción A — En 1 clic con Blueprint (Recomendada)
1. En tu panel de Render ve a **New + → Blueprint**.
2. Selecciona el repositorio `puntomarmaweb-creator/puntomarma` (rama `main`).
3. Render detectará automáticamente `render.yaml` (plan `free`, `DJANGO_DEBUG=False`, `MOCK_PAYMENT=True`, `SERVE_MEDIA=True`, `AUTO_SEED_DEMO=True`) y levantará la app con los datos e ilustraciones demo cargados.

### Opción B — Manual como Web Service
- **Runtime:** `Python 3`
- **Build Command:** `./build.sh`
- **Start Command:** `./start.sh`
- **Variables de entorno:** `DJANGO_SECRET_KEY` (valor aleatorio), `DJANGO_DEBUG=False`, `MOCK_PAYMENT=True`, `SERVE_MEDIA=True`, `AUTO_SEED_DEMO=True`.

---

## Paso Post-Demo: Activar Neon (PostgreSQL) + Cloudinary (Imágenes Persistentes)

El código ya incluye soporte nativo para **Neon Serverless Postgres** (`psycopg[binary]`, `sslmode=require` y `CONN_HEALTH_CHECKS=True`) y **Cloudinary** (`core/storage.py`) sin tocar vistas ni modelos. Cuando termines de mostrar el demo inicial y quieras persistencia real en Render (o cualquier PaaS/VPS):

1. **Base de datos en Neon (`https://neon.tech`):**
   - Crea un proyecto gratuito en Neon y copia el **Pooled Connection String**.
   - Agrégalo en las variables de entorno de Render como:
     ```env
     DATABASE_URL=postgresql://usuario:clave@ep-tu-instancia-pooler.aws.neon.tech/neondb?sslmode=require
     ```
2. **Imágenes en Cloudinary (`https://cloudinary.com`):**
   - En el Dashboard de Cloudinary copia la variable **API Environment variable** (`cloudinary://...`).
   - Agrégala en Render como:
     ```env
     CLOUDINARY_URL=cloudinary://API_KEY:API_SECRET@CLOUD_NAME
     ```
   - Automáticamente todas las portadas de blog, fotos insertadas en el editor en vivo, imágenes de productos y fotos de servicios se subirán al CDN de Cloudinary bajo la carpeta `puntomarma/`.
3. **Ajustar banderas de demo a modo persistente:**
   - Una vez cargada la base inicial (el primer arranque con `AUTO_SEED_DEMO=True` poblará Neon y subirá las láminas base a Cloudinary), cambia en Render:
     ```env
     AUTO_SEED_DEMO=False
     SERVE_MEDIA=False
     ```

---

## Despliegue en Producción (VPS Linux con PostgreSQL + Gunicorn + Caddy/Nginx)
1. Copiar `.env.example` a `.env` y configurar:
   - `DJANGO_DEBUG=False`
   - `DJANGO_SECRET_KEY=<clave-larga-y-segura>`
   - `DJANGO_ALLOWED_HOSTS=tudominio.cl,www.tudominio.cl`
   - `DB_ENGINE=django.db.backends.postgresql` junto a `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`.
   - `MOCK_PAYMENT=False` y credenciales de `mercadopago` o `flow`.
2. Instalar el driver de PostgreSQL, recolectar archivos estáticos y aplicar migraciones:
   ```bash
   pip install "psycopg[binary]>=3.2"
   python manage.py collectstatic --noinput
   python manage.py migrate
   ```
3. Ejecutar con Gunicorn detrás de Nginx o Caddy (sirviendo `/static/` desde `staticfiles/` y `/media/` desde `media/`):
   ```bash
   gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3
   ```
