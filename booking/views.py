from datetime import date

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone

from orders.services import OrderDomainError, create_order
from payments.services import PaymentGatewayError, initiate_payment
from .forms import BookingPublicForm
from .models import Service
from .services import (
    expire_stale_appointments,
    get_available_slots,
    get_upcoming_available_dates,
)


def _resolve_selected_service(request) -> Service | None:
    raw = request.GET.get("service") or request.GET.get("servicio") or request.POST.get("service")
    active_qs = Service.objects.active()
    if raw:
        if str(raw).isdigit():
            svc = active_qs.filter(pk=int(raw)).first()
            if svc:
                return svc
        svc = active_qs.filter(slug=str(raw)).first()
        if svc:
            return svc
    return active_qs.first()


def _resolve_selected_date(request, upcoming_dates: list[dict]) -> date:
    raw_date = request.GET.get("date") or request.GET.get("fecha") or request.POST.get("date")
    if raw_date:
        try:
            return date.fromisoformat(str(raw_date))
        except ValueError:
            pass
    for entry in upcoming_dates:
        if entry["has_slots"]:
            return entry["date"]
    return timezone.localdate()


def booking_page(request):
    """
    Flujo independiente de agendamiento con pago obligatorio por adelantado:
    Elegir servicio -> Elegir fecha y bloque disponible -> Ingresar datos -> Pagar para confirmar cita.
    No interactúa ni se mezcla con el carrito de productos de la tienda.
    """
    expire_stale_appointments()
    services = list(Service.objects.active())
    selected_service = _resolve_selected_service(request)
    upcoming_dates = (
        get_upcoming_available_dates(selected_service, days_ahead=14) if selected_service else []
    )
    selected_date = _resolve_selected_date(request, upcoming_dates)

    if request.method == "POST":
        form = BookingPublicForm(request.POST)
        if form.is_valid():
            svc: Service = form.cleaned_data["service"]
            target_date: date = form.cleaned_data["date"]
            start_time = form.cleaned_data["start_time"]
            selected_service = svc
            selected_date = target_date

            try:
                order = create_order(
                    customer_name=form.cleaned_data["customer_name"],
                    customer_email=form.cleaned_data["customer_email"],
                    customer_phone=form.cleaned_data["customer_phone"],
                    notes=form.cleaned_data.get("notes", ""),
                    booking_data={
                        "service_id": svc.id,
                        "date": target_date,
                        "start_time": start_time,
                        "notes": form.cleaned_data.get("notes", ""),
                    },
                )
                payment = initiate_payment(order, request)
                return redirect(payment.redirect_url)
            except (OrderDomainError, PaymentGatewayError) as exc:
                messages.error(request, str(exc))
        else:
            if "start_time" in form.errors:
                messages.warning(request, "Por favor selecciona un bloque horario disponible.")
    else:
        initial = {
            "service": selected_service,
            "date": selected_date.isoformat(),
        }
        form = BookingPublicForm(initial=initial)

    available_slots = (
        get_available_slots(selected_service, selected_date) if selected_service else []
    )
    upcoming_dates = (
        get_upcoming_available_dates(selected_service, days_ahead=14) if selected_service else []
    )

    return render(
        request,
        "booking/booking_page.html",
        {
            "services": services,
            "selected_service": selected_service,
            "selected_date": selected_date,
            "available_slots": available_slots,
            "upcoming_dates": upcoming_dates,
            "form": form,
        },
    )


def available_slots_partial(request):
    expire_stale_appointments()
    selected_service = _resolve_selected_service(request)
    raw_date = request.GET.get("date")
    try:
        selected_date = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
    except ValueError:
        selected_date = timezone.localdate()

    available_slots = (
        get_available_slots(selected_service, selected_date) if selected_service else []
    )
    return render(
        request,
        "booking/partials/available_slots.html",
        {
            "selected_service": selected_service,
            "selected_date": selected_date,
            "available_slots": available_slots,
        },
    )
