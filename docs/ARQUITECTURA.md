# Guía Completa del Sistema — Punto Marma (Django 5 MVP)

Este documento explica en detalle cómo está construido y cómo funciona internamente cada módulo de **Punto Marma**, tanto desde la experiencia del cliente público como desde la operación diaria de la administradora y la lógica transaccional del backend.

---

## 1. Arquitectura General y Principios de Diseño

El sistema se basa en tres decisiones estructurales pensadas para mantener la plataforma simple de operar, segura en inventario/horarios y fácil de re-estilizar cuando se defina la identidad visual definitiva:

1. **Capa visual fija en código (cero edición visual desde base de datos):** Todos los colores, tipografías, bordes, radios y sombras están declarados como tokens CSS (`:root`) en [`static/css/theme.css`](../static/css/theme.css) y estructurados en [`templates/base.html`](../templates/base.html) y [`templates/panel/base_panel.html`](../templates/panel/base_panel.html). La administradora nunca corre riesgo de desarmar el diseño desde el panel.
2. **Separación estricta entre Agendamiento y Tienda:** El flujo de reserva de terapias (`/agendar/`) y el carrito de productos (`/tienda/carrito/`) funcionan de manera 100% independiente. Toda cita exige **pago aprobado por adelantado** para quedar agendada.
3. **Moneda chilena nativa (CLP sin decimales):** Todos los precios y subtotales se almacenan como enteros (`IntegerField`, ej. `36000`) y se formatean de manera uniforme con puntos de miles (`$36.000`) mediante [`core/utils.py`](../core/utils.py) y el filtro `|clp` en [`core/templatetags/clp_tags.py`](../core/templatetags/clp_tags.py).

```mermaid
flowchart TD
    Public["Visitante / Cliente"]
    Admin["Administradora (is_staff)"]

    subgraph PublicSite["Sitio Público (Templates + theme.css + HTMX)"]
        Home["Portada Fija (/)"]
        BookingUI["Agendar Hora (/agendar/)"]
        ShopUI["Tienda y Carrito (/tienda/)"]
        BlogUI["Blog (/blog/)"]
    end

    subgraph CustomPanel["Panel Operativo Propio (/mi-panel/)"]
        PanelBlog["1. Gestión Blog + Visor en Vivo"]
        PanelShop["2. Productos, Stock y Ventas"]
        PanelSched["3. Horario, Bloqueos y Citas"]
    end

    subgraph Domain["Capa de Dominio y Servicios"]
        AvailEngine["Motor Disponibilidad (booking/services.py)"]
        OrderEngine["Motor Transaccional (orders/services.py)"]
        PayGateway["Servicio de Pagos (payments/services.py)"]
        Sanitizer["Sanitizador HTML + Pillow (blog/sanitizers.py)"]
    end

    Gateways["Simulador Mock / Mercado Pago / Flow.cl"]
    DB[("SQLite Local / PostgreSQL en VPS")]

    Public --> PublicSite
    Admin --> CustomPanel

    BookingUI --> AvailEngine
    BookingUI --> OrderEngine
    ShopUI --> OrderEngine
    OrderEngine --> PayGateway
    PayGateway <--> Gateways

    PanelBlog --> Sanitizer
    PanelShop --> OrderEngine
    PanelSched --> AvailEngine

    AvailEngine --> DB
    OrderEngine --> DB
    Sanitizer --> DB
```

> [!TIP]
> Para cambiar colores, fuentes o estilo general cuando esté listo el branding final, solo debes editar el bloque `:root` al inicio de [`static/css/theme.css`](../static/css/theme.css). El cambio impacta automáticamente tanto el sitio público como `/mi-panel/`.

---

## 2. Mapa de Módulos (Apps Django)

| Módulo | Archivos Principales | Responsabilidad |
| :--- | :--- | :--- |
| **`config`** | [`config/settings.py`](../config/settings.py), [`config/urls.py`](../config/urls.py) | Configuración central, lectura automática de `.env`, localización `es-cl` (`America/Santiago`), soporte SQLite/PostgreSQL y ruteo raíz. |
| **`core`** | [`core/views.py`](../core/views.py), [`core/context_processors.py`](../core/context_processors.py), [`seed_demo.py`](../core/management/commands/seed_demo.py) | Portada `/`, contador global del carrito en cabecera, formateador `|clp`, generador de slugs únicos y carga idempotente de datos demo. |
| **`booking`** | [`booking/models.py`](../booking/models.py), [`booking/services.py`](../booking/services.py), [`booking/views.py`](../booking/views.py) | Terapias (`Service`), horario semanal (`WeeklyAvailability`), bloqueos (`BlockedSlot`), citas (`Appointment`) y cálculo exacto de bloques libres. |
| **`shop`** | [`shop/models.py`](../shop/models.py), [`shop/cart.py`](../shop/cart.py), [`shop/views.py`](../shop/views.py) | Catálogo de productos físicos y carrito en sesión **exclusivo para tienda** con validación de stock en tiempo real. |
| **`orders`** | [`orders/models.py`](../orders/models.py), [`orders/services.py`](../orders/services.py), [`orders/views.py`](../orders/views.py) | Órdenes (`Order` / `OrderItem`), retención temporal de 15 min, descuento idempotente de stock y confirmación/cancelación atómica. |
| **`payments`** | [`payments/services.py`](../payments/services.py), [`payments/views.py`](../payments/views.py) | Pasarela desacoplada con modo simulador (`MOCK_PAYMENT=True`), adaptadores para **Mercado Pago** y **Flow.cl**, y webhooks firmados (`HMAC-SHA256`). |
| **`blog`** | [`blog/models.py`](../blog/models.py), [`blog/sanitizers.py`](../blog/sanitizers.py), [`blog/views.py`](../blog/views.py) | Artículos (`borrador` / `publicado`), sanitización HTML segura en servidor y vistas públicas `/blog/` y `/blog/<slug>/`. |
| **`panel`** | [`panel/views.py`](../panel/views.py), [`panel/forms.py`](../panel/forms.py), [`panel/decorators.py`](../panel/decorators.py) | Backoffice propio en `/mi-panel/` enfocado únicamente en las 3 áreas operativas diarias. |

---

## 3. Motor de Disponibilidad y Agendamiento Prepago (`booking`)

### Cómo se calculan los bloques horarios libres
En [`booking/services.py`](../booking/services.py), la función `get_available_slots(service, target_date)` evalúa cuatro capas en tiempo real:

1. **Horario semanal recurrente (`WeeklyAvailability`):** Toma los tramos activos para el día de la semana (`0 = Lunes` a `6 = Domingo`), por ejemplo `09:30 - 13:30` y `15:00 - 19:30`. El modelo impide guardar tramos superpuestos en el mismo día.
2. **Bloqueos puntuales (`BlockedSlot`):** Resta días libres completos, rangos de fechas (vacaciones) o bloqueos de horas específicas (ej. trámite de `15:00` a `17:00`).
3. **Duración + descanso posterior (`buffer_minutes`):**
   - Cada servicio tiene `duration_minutes` (ej. `60 min`) y `buffer_minutes` (ej. `15 min` de descanso entre pacientes).
   - Si una paciente agenda de `09:30` a `10:30` con `15 min` de descanso, el motor bloquea hasta las `10:45` y ofrece automáticamente las **`10:45`** como siguiente inicio disponible para no desperdiciar minutos entre turnos.
   - Al final de un turno (ej. `12:30` en un turno que cierra a las `13:30`), una sesión de `60 min` sí cabe porque el descanso ocurre fuera del horario de atención.
4. **Retención temporal de 15 minutos (`PENDING_PAYMENT`):**
   - Cuando alguien inicia el pago en `/agendar/`, el bloque queda retenido durante **15 minutos** (`BOOKING_HOLD_MINUTES = 15`) para evitar que dos personas paguen la misma hora simultáneamente.
   - Si el pago no se aprueba en esos 15 minutos (o es rechazado), el bloque **vuelve a quedar libre automáticamente**.

### Ciclo de vida obligatorio de pago para agendar

```mermaid
sequenceDiagram
    actor Cliente
    participant Agenda as /agendar/ (booking)
    participant Ordenes as orders/services.py
    participant Pagos as Pasarela (Mock / Flow / MP)

    Cliente->>Agenda: Elige servicio, fecha, hora y completa sus datos
    Agenda->>Ordenes: create_order(booking_data=...) con bloqueo select_for_update()
    Ordenes-->>Agenda: Crea Order(PENDING) + Appointment(PENDING_PAYMENT, expira en 15m)
    Agenda-->>Cliente: Redirige de inmediato a la pasarela de pago

    alt Pago Aprobado (APPROVED)
        Pagos->>Ordenes: confirm_order_payment(order_id)
        Ordenes-->>Cliente: Order pasa a PAID y Appointment pasa a CONFIRMED (Hora agendada)
    else Pago Rechazado (REJECTED) o pasan 15 minutos
        Pagos->>Ordenes: cancel_order() / expire_stale_orders()
        Ordenes-->>Cliente: Cita pasa a CANCELLED y el horario queda libre de inmediato
    end
```

> [!IMPORTANT]
> Una cita **nunca** entra como agendada mientras no esté pagada (`PAID`). No se mezcla con productos del carrito de tienda, ni existe botón de confirmación manual sin pago en `/mi-panel/agendamientos/`.

---

## 4. Tienda, Carrito e Inventario Transaccional (`shop` + `orders`)

1. **Catálogo y Carrito en Sesión ([`shop/cart.py`](../shop/cart.py)):**
   - Almacena únicamente productos físicos en `request.session["puntomarma_cart"]`.
   - Valida en cada acción que el producto siga activo y que la cantidad solicitada no supere `product.stock`.
   - Al pulsar **Agregar** en portada o catálogo, HTMX actualiza al instante la píldora `Carrito (N)` del encabezado y muestra un aviso sin recargar toda la página ([`cart_feedback_oob.html`](../templates/shop/partials/cart_feedback_oob.html)).
2. **Checkout de Tienda (`/orden/checkout/`):**
   - Solicita nombre, correo, teléfono y dirección de despacho (o indicación de retiro en consulta).
   - Llama a `create_order(product_items=...)` en [`orders/services.py`](../orders/services.py), bloqueando las filas en base de datos con `select_for_update()` para evitar sobreventa si dos clientes compran la última unidad al mismo tiempo.
3. **Descuento Idempotente y Reposición de Stock:**
   - El stock se descuenta únicamente al confirmarse el pago (`confirm_order_payment`) y marca la bandera `order.stock_deducted = True`. Si una pasarela reenvía el mismo webhook dos veces, el sistema detecta que ya está `PAID` y **jamás descuenta el stock por duplicado**.
   - Si la administradora cancela una venta pagada desde `/mi-panel/ventas/`, `cancel_order()` **repone automáticamente las unidades** al inventario del producto.

### Estados de una Orden (`Order`)

| Campo | Valores | Cuándo aplica |
| :--- | :--- | :--- |
| **`status` (Pago)** | `PENDING`, `PAID`, `CANCELLED`, `EXPIRED` | Todas las órdenes (tanto compras de tienda como pagos de agendamientos). |
| **`fulfillment_status` (Entrega)** | `PENDING_FULFILLMENT`, `PREPARING`, `SHIPPED_OR_DELIVERED` | Solo órdenes con productos físicos (`has_products = True`). |

---

## 5. Blog con Editor 100% Visual y Visor en Vivo (`blog` + `panel`)

En `/mi-panel/blog/nuevo/` y `/mi-panel/blog/<id>/editar/`, la administradora cuenta con un entorno editorial visual sin código HTML técnico ([`post_form.html`](../templates/panel/blog/post_form.html) + [`blog_editor.js`](../static/js/blog_editor.js)):

- **Visor en vivo lado a lado:** Muestra en tiempo real cómo se verá exactamente el artículo en el sitio público (título, extracto destacado, estado `borrador`/`publicado`, previsualización inmediata de la foto de portada al elegirla desde el equipo, cuerpo completo y tiempo estimado de lectura). Permite alternar entre **Editor + Visor en vivo**, **Solo Editor** y **Visor completo**.
- **Herramientas de formato visual:** Párrafo (`P`), encabezados (`H2`, `H3`), **negrita**, *cursiva*, subrayado, tachado, listas con viñetas o numeradas, citas destacadas, separadores y botón **Limpiar formato**.
- **Inserción multimedia amigable:**
  - **🔗 URL:** Ventana para insertar enlaces con texto visible y opción de abrir en nueva pestaña.
  - **🖼 Foto:** Permite **subir una imagen directamente desde el computador** (validada con `Pillow` y límite de 8 MB en `/mi-panel/blog/subir-imagen/`) o pegar una URL externa, incluyendo descripción alternativa y pie de foto.
  - **🎬 Video:** Basta pegar cualquier enlace normal de **YouTube**, **YouTube Shorts**, **Vimeo** o un archivo `.mp4`/`.webm`; el editor lo transforma automáticamente en un reproductor responsivo 16:9.
- **Seguridad XSS en Backend ([`blog/sanitizers.py`](../blog/sanitizers.py)):** Tanto al guardar el formulario como al mostrar en `/blog/<slug>/` con el filtro `|blog_html` ([`blog_tags.py`](../blog/templatetags/blog_tags.py)), un sanitizador de lista blanca conserva el formato, imágenes y embeds confiables (`youtube-nocookie.com`, `youtube.com`, `player.vimeo.com`) y elimina cualquier `<script>`, evento inline o protocolo `javascript:`.

---

## 6. Pasarela de Pagos Desacoplada para Chile (`payments`)

El módulo [`payments/services.py`](../payments/services.py) implementa el patrón Adaptador para cambiar entre desarrollo y producción mediante variables de entorno en `.env`:

- **Modo Desarrollo (`MOCK_PAYMENT=True`):** Redirige a `/pagos/simulador/<uuid>/` ([`mock_gateway.html`](../templates/payments/mock_gateway.html)), donde se pueden probar con un clic los tres escenarios reales:
  1. **Aprobado (`APPROVED`):** Marca `PAID`, confirma la cita o descuenta stock.
  2. **En espera (`PENDING`):** Mantiene la orden pendiente sin agendar la hora (expira a los 15 minutos).
  3. **Rechazado (`REJECTED`):** Cancela la orden y libera de inmediato el horario.
- **Modo Producción (`MOCK_PAYMENT=False`):**
  - `MercadoPagoGateway`: Crea preferencias en **Mercado Pago Chile** con moneda `CLP` entera y URLs de retorno/webhook.
  - `FlowGateway`: Firma parámetros con `HMAC-SHA256` (`sign_flow_params`) según el estándar de la API de **Flow.cl** (`/payment/create`).
  - **Receptor de Webhooks (`/pagos/webhook/<provider>/`):** Verifica la firma criptográfica `X-Webhook-Signature` con `PAYMENT_WEBHOOK_SECRET` y actualiza la orden de forma atómica.

---

## 7. Panel Operativo Propio (`/mi-panel/`)

El panel está protegido por el decorador `@panel_staff_required` ([`panel/decorators.py`](../panel/decorators.py)): si alguien no ha iniciado sesión lo envía a `/mi-panel/login/`, y si un usuario sin permiso `is_staff` intenta entrar recibe una pantalla `403`.

Sus vistas cubren exclusivamente la operación diaria:
1. **Resumen Diario (`/mi-panel/`):** Indicadores rápidos de próximas citas confirmadas, pedidos pagados pendientes de entrega, alertas de productos con stock bajo (`<= 3` unidades) y conteo de artículos del blog.
2. **Área 1 — Blog (`/mi-panel/blog/`):** Buscador, filtro por estado (`publicado` / `borrador`), cambio rápido de estado en línea con HTMX, editor visual con visor en vivo y eliminación con confirmación.
3. **Área 2 — Productos y Ventas (`/mi-panel/productos/` y `/mi-panel/ventas/`):**
   - En **Productos**: creación/edición en CLP, ajuste rápido de stock en la misma fila (`-1`, `+1` o número exacto vía HTMX), activar/desactivar visibilidad y eliminar (conservando intacto el historial de ventas pasadas gracias a snapshots en `OrderItem`).
   - En **Ventas (`/mi-panel/ventas/`)**: muestra **exclusivamente ventas de productos físicos de la tienda** (`has_products = True`, sin mezclar masajes agendados); permite filtrar por cliente, estado de pago y estado de entrega, cambiar el despacho (`Pendiente de entrega` → `En preparación` → `Enviado / Entregado`) o cancelar con reposición automática de stock.
4. **Área 3 — Horario y Agendamientos (`/mi-panel/agendamientos/`, `/mi-panel/horario/` y `/mi-panel/servicios/`):**
   - En **Agendamientos**: es el **único lugar donde se visualizan y gestionan los masajes agendados**, mostrando por defecto únicamente las **citas pagadas** (`CONFIRMED` y `COMPLETED`) junto a su código y referencia de pago, filtrables por período o fecha exacta, con botones rápidos para marcar como **Realizada** o **Cancelar liberando el bloque**.
   - En **Horario Disponible**: configuración de tramos semanales Lunes–Domingo y registro/eliminación de bloqueos de días completos, vacaciones o rangos horarios.
   - En **Servicios / Terapias**: administración de precios CLP, duración en minutos y tiempo de descanso entre citas sin necesidad de entrar al `/admin/` técnico de Django.

---

## 8. Comandos Clave y Paso a Producción

- **Datos de demostración:** `python manage.py seed_demo` (o `python manage.py seed_demo --reset-orders`) crea la cuenta `admin` / `PuntoMarma2026!`, 4 servicios, horario Lunes a Sábado, 1 bloqueo horario, 5 productos, 4 artículos con imágenes generadas por Pillow y órdenes/citas pagadas de ejemplo.
- **Suite de pruebas automatizadas:** `.venv/bin/python manage.py test -v 2` ejecuta **13 pruebas de integración y dominio** ([`booking/tests.py`](../booking/tests.py), [`orders/tests.py`](../orders/tests.py), [`payments/tests.py`](../payments/tests.py) y [`panel/tests.py`](../panel/tests.py)).
- **Producción en VPS Linux:** Al definir `DJANGO_DEBUG=False` en `.env`, [`config/settings.py`](../config/settings.py) activa cookies seguras HTTPS (`SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_PROXY_SSL_HEADER`) y permite conectar PostgreSQL (`DB_ENGINE=django.db.backends.postgresql`) detrás de **Gunicorn + Nginx o Caddy**.

