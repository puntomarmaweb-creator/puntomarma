"""
Motor de disponibilidad horaria para agendamientos terapéuticos.

Calcula bloques disponibles combinando:
1. Tramos recurrentes semanales activos (`WeeklyAvailability`).
2. Bloqueos puntuales de días completos, rangos de fechas o rangos horarios (`BlockedSlot`).
3. Citas confirmadas/realizadas (`CONFIRMED`, `COMPLETED`) + sus minutos de descanso posterior.
4. Reservas temporales en proceso de pago (`PENDING_PAYMENT`) vigentes (expiración de 15 min).
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from booking.models import Appointment, BlockedSlot, Service, WeeklyAvailability


@dataclass(frozen=True)
class TimeSlot:
    start_time: time
    end_time: time

    @property
    def start_str(self) -> str:
        return self.start_time.strftime("%H:%M")

    @property
    def end_str(self) -> str:
        return self.end_time.strftime("%H:%M")

    @property
    def label(self) -> str:
        return f"{self.start_str} - {self.end_str}"


def _time_to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _minutes_to_time(total_minutes: int) -> time:
    return time(hour=total_minutes // 60, minute=total_minutes % 60)


def expire_stale_appointments(now=None) -> int:
    """Cancela citas `PENDING_PAYMENT` cuyo tiempo de reserva temporal haya expirado."""
    now = now or timezone.now()
    stale_qs = Appointment.objects.filter(
        status=Appointment.Status.PENDING_PAYMENT,
        expires_at__isnull=False,
        expires_at__lte=now,
    )
    return stale_qs.update(status=Appointment.Status.CANCELLED, updated_at=now)


def get_available_slots(
    service: Service,
    target_date: date,
    *,
    now=None,
    step_minutes: int | None = None,
    exclude_appointment_id: int | None = None,
) -> list[TimeSlot]:
    """Devuelve la lista ordenada de bloques disponibles para un servicio en una fecha dada."""
    if not service or not service.is_active:
        return []

    now = now or timezone.now()
    local_now = timezone.localtime(now)
    today = local_now.date()

    if target_date < today:
        return []

    step = step_minutes or getattr(settings, "BOOKING_SLOT_STEP_MINUTES", 30)
    lead_minutes = getattr(settings, "BOOKING_MIN_LEAD_MINUTES", 30)

    weekly_windows = list(
        WeeklyAvailability.objects.filter(
            weekday=target_date.weekday(),
            is_active=True,
        ).order_by("start_time")
    )
    if not weekly_windows:
        return []

    blocked_slots = list(
        BlockedSlot.objects.filter(start_date__lte=target_date).filter(
            models.Q(end_date__gte=target_date)
            | models.Q(end_date__isnull=True, start_date=target_date)
        )
    )
    if any(b.is_full_day or not (b.start_time and b.end_time) for b in blocked_slots):
        return []

    active_appointments_qs = Appointment.objects.active_for_date(target_date, now=now)
    if exclude_appointment_id:
        active_appointments_qs = active_appointments_qs.exclude(pk=exclude_appointment_id)
    active_appointments = list(active_appointments_qs)

    duration = service.duration_minutes
    new_buffer = service.buffer_minutes

    # Precalcular intervalos en minutos desde medianoche para comparaciones exactas
    avail_intervals = [
        (_time_to_minutes(w.start_time), _time_to_minutes(w.end_time))
        for w in weekly_windows
    ]
    blocked_intervals = [
        (_time_to_minutes(b.start_time), _time_to_minutes(b.end_time))
        for b in blocked_slots
        if b.start_time and b.end_time
    ]
    appt_intervals = [
        (
            _time_to_minutes(a.start_time),
            _time_to_minutes(a.end_time) + a.buffer_minutes,
        )
        for a in active_appointments
    ]

    min_allowed_start = 0
    if target_date == today:
        earliest_dt = local_now + timedelta(minutes=lead_minutes)
        if earliest_dt.date() > today:
            return []
        min_allowed_start = _time_to_minutes(earliest_dt.time())

    # Generamos candidatos tanto en grilla regular como en puntos exactos post-descanso/bloqueo
    candidate_starts: set[int] = set()
    for w_start, w_end in avail_intervals:
        anchors = {w_start}
        for _, b_end in blocked_intervals:
            if w_start < b_end < w_end:
                anchors.add(b_end)
        for _, a_buffered_end in appt_intervals:
            if w_start < a_buffered_end < w_end:
                anchors.add(a_buffered_end)

        for anchor in anchors:
            cursor = anchor
            while cursor + duration <= w_end and cursor + duration <= 24 * 60:
                candidate_starts.add(cursor)
                cursor += step

    valid_slots: list[TimeSlot] = []
    for cand_start in sorted(candidate_starts):
        cand_end = cand_start + duration
        if cand_start < min_allowed_start or cand_end >= 24 * 60:
            continue

        # 1. Debe caber completo dentro de al menos un tramo semanal activo
        if not any(w_start <= cand_start and cand_end <= w_end for w_start, w_end in avail_intervals):
            continue

        # 2. No debe solaparse con ningún bloqueo horario puntual
        if any(not (cand_end <= b_start or cand_start >= b_end) for b_start, b_end in blocked_intervals):
            continue

        # 3. No debe chocar con citas activas respetando descanso posterior de ambas partes
        cand_buffered_end = cand_end + new_buffer
        if any(
            not (cand_buffered_end <= a_start or cand_start >= a_buffered_end)
            for a_start, a_buffered_end in appt_intervals
        ):
            continue

        valid_slots.append(
            TimeSlot(
                start_time=_minutes_to_time(cand_start),
                end_time=_minutes_to_time(cand_end),
            )
        )

    return valid_slots


def is_slot_available(
    service: Service,
    target_date: date,
    start_time: time,
    *,
    now=None,
    exclude_appointment_id: int | None = None,
) -> bool:
    """Valida si una hora de inicio específica está disponible para el servicio y fecha indicados."""
    if not service or not service.is_active:
        return False

    now = now or timezone.now()
    local_now = timezone.localtime(now)
    today = local_now.date()
    if target_date < today:
        return False

    cand_start = _time_to_minutes(start_time)
    cand_end = cand_start + service.duration_minutes
    if cand_end >= 24 * 60:
        return False

    if target_date == today:
        lead_minutes = getattr(settings, "BOOKING_MIN_LEAD_MINUTES", 30)
        earliest_dt = local_now + timedelta(minutes=lead_minutes)
        if earliest_dt.date() > today or cand_start < _time_to_minutes(earliest_dt.time()):
            return False

    weekly_windows = WeeklyAvailability.objects.filter(
        weekday=target_date.weekday(),
        is_active=True,
    )
    if not any(
        _time_to_minutes(w.start_time) <= cand_start and cand_end <= _time_to_minutes(w.end_time)
        for w in weekly_windows
    ):
        return False

    blocked_slots = list(
        BlockedSlot.objects.filter(start_date__lte=target_date).filter(
            models.Q(end_date__gte=target_date)
            | models.Q(end_date__isnull=True, start_date=target_date)
        )
    )
    for b in blocked_slots:
        if b.is_full_day or not (b.start_time and b.end_time):
            return False
        b_start = _time_to_minutes(b.start_time)
        b_end = _time_to_minutes(b.end_time)
        if not (cand_end <= b_start or cand_start >= b_end):
            return False

    active_appts = Appointment.objects.active_for_date(target_date, now=now)
    if exclude_appointment_id:
        active_appts = active_appts.exclude(pk=exclude_appointment_id)

    cand_buffered_end = cand_end + service.buffer_minutes
    for appt in active_appts:
        a_start = _time_to_minutes(appt.start_time)
        a_buffered_end = _time_to_minutes(appt.end_time) + appt.buffer_minutes
        if not (cand_buffered_end <= a_start or cand_start >= a_buffered_end):
            return False

    return True


def get_upcoming_available_dates(
    service: Service,
    days_ahead: int = 21,
    *,
    now=None,
) -> list[dict]:
    """Retorna resumen de los próximos días con conteo de bloques disponibles."""
    now = now or timezone.now()
    today = timezone.localtime(now).date()
    summary = []
    for offset in range(days_ahead):
        d = today + timedelta(days=offset)
        slots = get_available_slots(service, d, now=now)
        summary.append(
            {
                "date": d,
                "iso": d.isoformat(),
                "slots_count": len(slots),
                "has_slots": len(slots) > 0,
                "first_slot": slots[0].start_str if slots else None,
            }
        )
    return summary

