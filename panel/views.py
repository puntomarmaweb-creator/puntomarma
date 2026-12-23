from datetime import date
from pathlib import Path
import uuid

from django.contrib import messages
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.forms import AuthenticationForm
from django.core.files.storage import default_storage
from django.db import models, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from PIL import Image, UnidentifiedImageError

from blog.models import Post
from booking.models import Appointment, BlockedSlot, Service, WeeklyAvailability
from booking.services import is_slot_available
from orders.models import Order
from orders.services import (
    OrderDomainError,
    cancel_order,
    confirm_order_payment,
    expire_stale_orders,
)
from shop.models import Product
from .decorators import panel_staff_required
from .forms import (
    BlockedSlotForm,
    PostForm,
    ProductForm,
    ServiceForm,
    WeeklyAvailabilityForm,
)


def _is_htmx(request) -> bool:
    return request.headers.get("HX-Request") == "true"


# ==============================================================================
# Autenticación del Panel (/mi-panel/login/ y /mi-panel/salir/)
# ==============================================================================

def panel_login(request):
    if request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser):
        return redirect("panel:dashboard")

    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        auth_login(request, user)
        next_url = request.POST.get("next") or request.GET.get("next") or ""
        if next_url.startswith("/"):
            return redirect(next_url)
        return redirect("panel:dashboard")

    return render(
        request,
        "panel/login.html",
        {
            "form": form,
            "next": request.GET.get("next", ""),
        },
    )


@require_POST
def panel_logout(request):
    auth_logout(request)
    messages.info(request, "Has cerrado sesión correctamente.")
    return redirect("panel:login")


# ==============================================================================
# Resumen Operativo (/mi-panel/)
# ==============================================================================

@panel_staff_required
def dashboard(request):
    expire_stale_orders()
    today = timezone.localdate()

    upcoming_appointments = (
        Appointment.objects.select_related("service")
        .filter(date__gte=today, status=Appointment.Status.CONFIRMED)
        .order_by("date", "start_time")[:8]
    )
    pending_fulfillment_orders = (
        Order.objects.filter(
            status=Order.Status.PAID,
            has_products=True,
            fulfillment_status__in=[
                Order.FulfillmentStatus.PENDING_FULFILLMENT,
                Order.FulfillmentStatus.PREPARING,
            ],
        )
        .prefetch_related("items")[:6]
    )
    low_stock_products = Product.objects.filter(is_active=True, stock__lte=3).order_by("stock")[:6]

    kpis = {
        "confirmed_upcoming_count": Appointment.objects.filter(
            date__gte=today,
            status=Appointment.Status.CONFIRMED,
        ).count(),
        "pending_delivery_count": Order.objects.filter(
            status=Order.Status.PAID,
            has_products=True,
            fulfillment_status__in=[
                Order.FulfillmentStatus.PENDING_FULFILLMENT,
                Order.FulfillmentStatus.PREPARING,
            ],
        ).count(),
        "paid_orders_count": Order.objects.filter(
            has_products=True,
            status=Order.Status.PAID,
        ).count(),
        "published_posts_count": Post.objects.published().count(),
        "draft_posts_count": Post.objects.drafts().count(),
    }

    return render(
        request,
        "panel/dashboard.html",
        {
            "nav_section": "dashboard",
            "today": today,
            "kpis": kpis,
            "upcoming_appointments": upcoming_appointments,
            "pending_fulfillment_orders": pending_fulfillment_orders,
            "low_stock_products": low_stock_products,
        },
    )


@panel_staff_required
def panel_guide(request):
    """Guía práctica paso a paso sobre cómo utilizar el panel operativo."""
    return render(
        request,
        "panel/guide.html",
        {
            "nav_section": "guide",
        },
    )


# ==============================================================================
# Módulo 1: Blog (/mi-panel/blog/)
# ==============================================================================

@panel_staff_required
def post_list(request):
    status_filter = request.GET.get("estado", "")
    q = request.GET.get("q", "").strip()

    qs = Post.objects.all()
    if status_filter in {Post.Status.DRAFT, Post.Status.PUBLISHED}:
        qs = qs.filter(status=status_filter)
    if q:
        qs = qs.filter(models.Q(title__icontains=q) | models.Q(excerpt__icontains=q))

    return render(
        request,
        "panel/blog/post_list.html",
        {
            "nav_section": "blog",
            "posts": qs,
            "status_filter": status_filter,
            "q": q,
        },
    )


@panel_staff_required
def post_create(request):
    form = PostForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        post = form.save()
        messages.success(request, f"Artículo «{post.title}» creado correctamente.")
        return redirect("panel:post_list")

    return render(
        request,
        "panel/blog/post_form.html",
        {
            "nav_section": "blog",
            "form": form,
            "is_edit": False,
        },
    )


@panel_staff_required
def post_edit(request, pk: int):
    post = get_object_or_404(Post, pk=pk)
    form = PostForm(request.POST or None, request.FILES or None, instance=post)
    if request.method == "POST" and form.is_valid():
        post = form.save()
        messages.success(request, f"Artículo «{post.title}» actualizado.")
        return redirect("panel:post_list")

    return render(
        request,
        "panel/blog/post_form.html",
        {
            "nav_section": "blog",
            "form": form,
            "post": post,
            "is_edit": True,
        },
    )


@panel_staff_required
@require_POST
def post_toggle_status(request, pk: int):
    post = get_object_or_404(Post, pk=pk)
    post.toggle_status()
    if _is_htmx(request):
        return render(request, "panel/blog/partials/post_row.html", {"post": post})
    messages.success(request, f"Estado de «{post.title}» cambiado a {post.get_status_display()}.")
    return redirect("panel:post_list")


@panel_staff_required
def post_delete(request, pk: int):
    post = get_object_or_404(Post, pk=pk)
    if request.method == "POST":
        title = post.title
        post.delete()
        messages.success(request, f"Artículo «{title}» eliminado.")
        return redirect("panel:post_list")

    return render(
        request,
        "panel/confirm_delete.html",
        {
            "nav_section": "blog",
            "object_title": post.title,
            "object_type": "artículo del blog",
            "cancel_url_name": "panel:post_list",
        },
    )


@panel_staff_required
@require_POST
def post_upload_image(request):
    """Sube y valida con Pillow una imagen insertada dentro del cuerpo del artículo."""
    uploaded = request.FILES.get("image")
    if not uploaded:
        return JsonResponse({"ok": False, "error": "No se seleccionó ninguna imagen."}, status=400)

    if uploaded.size > 8 * 1024 * 1024:
        return JsonResponse({"ok": False, "error": "La imagen supera el máximo permitido (8 MB)."}, status=400)

    try:
        img = Image.open(uploaded)
        img.verify()
        fmt = (img.format or "JPEG").lower()
        uploaded.seek(0)
    except (UnidentifiedImageError, OSError, ValueError):
        return JsonResponse({"ok": False, "error": "El archivo no es una imagen válida."}, status=400)

    ext_map = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif"}
    ext = ext_map.get(fmt, Path(uploaded.name).suffix.lower() or ".jpg")
    today = timezone.localdate()
    rel_path = f"blog/inline/{today:%Y/%m}/{uuid.uuid4().hex[:12]}{ext}"
    saved_path = default_storage.save(rel_path, uploaded)
    return JsonResponse({"ok": True, "url": default_storage.url(saved_path)})


# ==============================================================================
# Módulo 2A: Productos (/mi-panel/productos/)
# ==============================================================================

@panel_staff_required
def product_list(request):
    active_filter = request.GET.get("activo", "")
    q = request.GET.get("q", "").strip()

    qs = Product.objects.all().order_by("name")
    if active_filter == "1":
        qs = qs.filter(is_active=True)
    elif active_filter == "0":
        qs = qs.filter(is_active=False)
    if q:
        qs = qs.filter(models.Q(name__icontains=q) | models.Q(description__icontains=q))

    return render(
        request,
        "panel/shop/product_list.html",
        {
            "nav_section": "shop",
            "products": qs,
            "active_filter": active_filter,
            "q": q,
        },
    )


@panel_staff_required
def product_create(request):
    form = ProductForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        messages.success(request, f"Producto «{product.name}» creado.")
        return redirect("panel:product_list")

    return render(
        request,
        "panel/shop/product_form.html",
        {
            "nav_section": "shop",
            "form": form,
            "is_edit": False,
        },
    )


@panel_staff_required
def product_edit(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        messages.success(request, f"Producto «{product.name}» actualizado.")
        return redirect("panel:product_list")

    return render(
        request,
        "panel/shop/product_form.html",
        {
            "nav_section": "shop",
            "form": form,
            "product": product,
            "is_edit": True,
        },
    )


@panel_staff_required
@require_POST
def product_adjust_stock(request, pk: int):
    with transaction.atomic():
        product = get_object_or_404(Product.objects.select_for_update(), pk=pk)
        if "stock" in request.POST and request.POST["stock"].strip() != "":
            try:
                new_stock = max(0, int(request.POST["stock"]))
                product.stock = new_stock
                product.save(update_fields=["stock", "updated_at"])
            except ValueError:
                pass
        elif "delta" in request.POST:
            try:
                delta = int(request.POST["delta"])
                product.stock = max(0, product.stock + delta)
                product.save(update_fields=["stock", "updated_at"])
            except ValueError:
                pass

    if _is_htmx(request):
        return render(request, "panel/shop/partials/product_row.html", {"product": product})

    messages.success(request, f"Stock de «{product.name}» actualizado a {product.stock}.")
    return redirect("panel:product_list")


@panel_staff_required
@require_POST
def product_toggle_active(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    product.is_active = not product.is_active
    product.save(update_fields=["is_active", "updated_at"])

    if _is_htmx(request):
        return render(request, "panel/shop/partials/product_row.html", {"product": product})

    estado = "activado" if product.is_active else "desactivado"
    messages.success(request, f"Producto «{product.name}» {estado}.")
    return redirect("panel:product_list")


@panel_staff_required
def product_delete(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        name = product.name
        product.delete()
        messages.success(request, f"Producto «{name}» eliminado.")
        return redirect("panel:product_list")

    return render(
        request,
        "panel/confirm_delete.html",
        {
            "nav_section": "shop",
            "object_title": product.name,
            "object_type": "producto",
            "cancel_url_name": "panel:product_list",
        },
    )


# ==============================================================================
# Módulo 2B: Ventas de Tienda (/mi-panel/ventas/) — Exclusivo Productos
# ==============================================================================

@panel_staff_required
def order_list(request):
    expire_stale_orders()
    status_filter = request.GET.get("estado", "")
    fulfillment_filter = request.GET.get("entrega", "")
    q = request.GET.get("q", "").strip()

    qs = Order.objects.filter(has_products=True).prefetch_related("items")
    if status_filter in dict(Order.Status.choices):
        qs = qs.filter(status=status_filter)
    if fulfillment_filter in dict(Order.FulfillmentStatus.choices):
        qs = qs.filter(fulfillment_status=fulfillment_filter)
    if q:
        qs = qs.filter(
            models.Q(customer_name__icontains=q)
            | models.Q(customer_email__icontains=q)
            | models.Q(customer_phone__icontains=q)
        )

    return render(
        request,
        "panel/orders/order_list.html",
        {
            "nav_section": "shop",
            "orders": qs,
            "status_filter": status_filter,
            "fulfillment_filter": fulfillment_filter,
            "status_choices": Order.Status.choices,
            "fulfillment_choices": Order.FulfillmentStatus.choices,
            "q": q,
        },
    )


@panel_staff_required
def order_detail_panel(request, pk: int):
    expire_stale_orders()
    order = get_object_or_404(
        Order.objects.filter(has_products=True).prefetch_related("items", "items__product"),
        pk=pk,
    )
    return render(
        request,
        "panel/orders/order_detail.html",
        {
            "nav_section": "shop",
            "order": order,
            "fulfillment_choices": Order.FulfillmentStatus.choices,
        },
    )


@panel_staff_required
@require_POST
def order_update_fulfillment(request, pk: int):
    order = get_object_or_404(Order, pk=pk, has_products=True)
    new_status = request.POST.get("fulfillment_status", "")
    if new_status in dict(Order.FulfillmentStatus.choices):
        order.fulfillment_status = new_status
        order.save(update_fields=["fulfillment_status", "updated_at"])
        if not _is_htmx(request):
            messages.success(
                request,
                f"Estado de entrega de {order.code} actualizado a «{order.get_fulfillment_status_display()}».",
            )

    if _is_htmx(request):
        order = Order.objects.filter(has_products=True).prefetch_related("items").get(pk=order.pk)
        return render(
            request,
            "panel/orders/partials/order_row.html",
            {
                "order": order,
                "fulfillment_choices": Order.FulfillmentStatus.choices,
            },
        )

    next_url = request.POST.get("next") or ""
    if next_url.startswith("/"):
        return redirect(next_url)
    return redirect("panel:order_list")


@panel_staff_required
@require_POST
def order_confirm_manual(request, pk: int):
    order = get_object_or_404(Order, pk=pk, has_products=True)
    try:
        confirm_order_payment(order.id, provider="manual", payment_reference=f"MANUAL-{order.code}")
        messages.success(request, f"Venta {order.code} marcada como pagada manualmente.")
    except OrderDomainError as exc:
        messages.error(request, str(exc))

    next_url = request.POST.get("next") or ""
    if next_url.startswith("/"):
        return redirect(next_url)
    return redirect("panel:order_detail", pk=order.pk)


@panel_staff_required
@require_POST
def order_cancel_panel(request, pk: int):
    order = get_object_or_404(Order, pk=pk, has_products=True)
    cancel_order(order.id, mark_expired=False)
    messages.warning(
        request,
        f"Venta {order.code} cancelada. Se repuso el stock descontado al inventario.",
    )
    next_url = request.POST.get("next") or ""
    if next_url.startswith("/"):
        return redirect(next_url)
    return redirect("panel:order_list")


# ==============================================================================
# Módulo 3A: Agendamientos (/mi-panel/agendamientos/)
# ==============================================================================

@panel_staff_required
def appointment_list(request):
    expire_stale_orders()
    today = timezone.localdate()

    status_filter = request.GET.get("estado", "")
    date_filter = request.GET.get("fecha", "")
    scope = request.GET.get("alcance", "proximas")

    qs = Appointment.objects.select_related("service").prefetch_related("order_items__order")

    if date_filter:
        try:
            parsed_date = date.fromisoformat(date_filter)
            qs = qs.filter(date=parsed_date)
            scope = "fecha"
        except ValueError:
            date_filter = ""

    if not date_filter:
        if scope == "hoy":
            qs = qs.filter(date=today)
        elif scope == "proximas":
            qs = qs.filter(date__gte=today)

    if status_filter == "TODOS":
        pass
    elif status_filter in dict(Appointment.Status.choices):
        qs = qs.filter(status=status_filter)
    else:
        # Por defecto mostramos únicamente citas pagadas (CONFIRMED / COMPLETED)
        qs = qs.filter(
            status__in=[Appointment.Status.CONFIRMED, Appointment.Status.COMPLETED]
        )

    qs = qs.order_by("date", "start_time")

    return render(
        request,
        "panel/booking/appointment_list.html",
        {
            "nav_section": "booking",
            "appointments": qs,
            "today": today,
            "status_filter": status_filter,
            "date_filter": date_filter,
            "scope": scope,
            "status_choices": Appointment.Status.choices,
        },
    )


@panel_staff_required
@require_POST
def appointment_change_status(request, pk: int):
    action = request.POST.get("action", "")
    appt = get_object_or_404(
        Appointment.objects.select_related("service").prefetch_related("order_items__order"),
        pk=pk,
    )

    if action == "complete":
        if appt.status == Appointment.Status.CONFIRMED:
            appt.status = Appointment.Status.COMPLETED
            appt.expires_at = None
            appt.save(update_fields=["status", "expires_at", "updated_at"])
            if not _is_htmx(request):
                messages.success(request, f"Cita de {appt.customer_name} marcada como realizada.")

    elif action == "cancel":
        appt.status = Appointment.Status.CANCELLED
        appt.expires_at = None
        appt.save(update_fields=["status", "expires_at", "updated_at"])
        linked_item = appt.order_items.select_related("order").first()
        if (
            linked_item
            and linked_item.order
            and not linked_item.order.has_products
            and linked_item.order.status in (Order.Status.PENDING, Order.Status.PAID)
        ):
            cancel_order(linked_item.order.id)
        if not _is_htmx(request):
            messages.warning(request, f"Cita de {appt.customer_name} cancelada. El horario quedó libre.")

    if _is_htmx(request):
        appt = Appointment.objects.select_related("service").prefetch_related("order_items__order").get(pk=appt.pk)
        return render(request, "panel/booking/partials/appointment_row.html", {"appt": appt})

    return redirect("panel:appointment_list")


# ==============================================================================
# Módulo 3B: Horario Disponible, Bloqueos y Servicios (/mi-panel/horario/)
# ==============================================================================

@panel_staff_required
def schedule_manage(request):
    today = timezone.localdate()
    avail_form = WeeklyAvailabilityForm()
    block_form = BlockedSlotForm(initial={"start_date": today.isoformat()})

    if request.method == "POST":
        form_type = request.POST.get("form_type")
        if form_type == "weekly":
            avail_form = WeeklyAvailabilityForm(request.POST)
            if avail_form.is_valid():
                slot = avail_form.save()
                messages.success(request, f"Franja agregada: {slot}.")
                return redirect("panel:schedule")
        elif form_type == "block":
            block_form = BlockedSlotForm(request.POST)
            if block_form.is_valid():
                block = block_form.save()
                messages.success(request, f"Bloqueo registrado: {block}.")
                return redirect("panel:schedule")

    weekly_slots = WeeklyAvailability.objects.all().order_by("weekday", "start_time")
    grouped_days = []
    for day_val, day_label in WeeklyAvailability.Weekday.choices:
        grouped_days.append(
            {
                "weekday": day_val,
                "label": day_label,
                "slots": [s for s in weekly_slots if s.weekday == day_val],
            }
        )

    blocked_slots = BlockedSlot.objects.filter(
        models.Q(end_date__gte=today) | models.Q(end_date__isnull=True, start_date__gte=today)
    ).order_by("start_date", "start_time")

    return render(
        request,
        "panel/booking/schedule.html",
        {
            "nav_section": "booking",
            "grouped_days": grouped_days,
            "blocked_slots": blocked_slots,
            "avail_form": avail_form,
            "block_form": block_form,
        },
    )


@panel_staff_required
@require_POST
def weekly_slot_toggle(request, pk: int):
    slot = get_object_or_404(WeeklyAvailability, pk=pk)
    slot.is_active = not slot.is_active
    try:
        slot.full_clean()
        slot.save(update_fields=["is_active"])
        messages.success(request, f"Franja actualizada: {slot}.")
    except Exception as exc:
        messages.error(request, f"No se pudo activar la franja por superposición: {exc}")
    return redirect("panel:schedule")


@panel_staff_required
@require_POST
def weekly_slot_delete(request, pk: int):
    slot = get_object_or_404(WeeklyAvailability, pk=pk)
    slot.delete()
    messages.info(request, "Franja semanal eliminada.")
    return redirect("panel:schedule")


@panel_staff_required
@require_POST
def blocked_slot_delete(request, pk: int):
    block = get_object_or_404(BlockedSlot, pk=pk)
    block.delete()
    messages.info(request, "Bloqueo de fecha/hora eliminado.")
    return redirect("panel:schedule")


@panel_staff_required
def service_list(request):
    services = Service.objects.all().order_by("name")
    return render(
        request,
        "panel/booking/service_list.html",
        {
            "nav_section": "booking",
            "services": services,
        },
    )


@panel_staff_required
def service_create(request):
    form = ServiceForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        service = form.save()
        messages.success(request, f"Servicio «{service.name}» creado.")
        return redirect("panel:service_list")

    return render(
        request,
        "panel/booking/service_form.html",
        {
            "nav_section": "booking",
            "form": form,
            "is_edit": False,
        },
    )


@panel_staff_required
def service_edit(request, pk: int):
    service = get_object_or_404(Service, pk=pk)
    form = ServiceForm(request.POST or None, request.FILES or None, instance=service)
    if request.method == "POST" and form.is_valid():
        service = form.save()
        messages.success(request, f"Servicio «{service.name}» actualizado.")
        return redirect("panel:service_list")

    return render(
        request,
        "panel/booking/service_form.html",
        {
            "nav_section": "booking",
            "form": form,
            "service": service,
            "is_edit": True,
        },
    )


@panel_staff_required
@require_POST
def service_toggle_active(request, pk: int):
    service = get_object_or_404(Service, pk=pk)
    service.is_active = not service.is_active
    service.save(update_fields=["is_active", "updated_at"])
    messages.success(
        request,
        f"Servicio «{service.name}» {'activado' if service.is_active else 'desactivado'}.",
    )
    return redirect("panel:service_list")

