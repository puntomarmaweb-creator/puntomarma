from datetime import time, timedelta

from django.test import TestCase
from django.utils import timezone

from booking.models import Appointment, BlockedSlot, Service, WeeklyAvailability
from booking.services import get_available_slots, is_slot_available


class AvailabilityEngineTests(TestCase):
    def setUp(self):
        self.service = Service.objects.create(
            name="Masaje Marma 60",
            description="Sesión 60 min",
            duration_minutes=60,
            buffer_minutes=15,
            price=35000,
            is_active=True,
        )
        # Buscar el próximo lunes para tener una fecha futura determinista
        today = timezone.localdate()
        days_until_monday = (7 - today.weekday()) % 7 or 7
        self.target_monday = today + timedelta(days=days_until_monday)

        WeeklyAvailability.objects.create(
            weekday=WeeklyAvailability.Weekday.MONDAY,
            start_time=time(9, 0),
            end_time=time(13, 0),
            is_active=True,
        )

    def test_slots_respect_shift_and_buffer_between_appointments(self):
        slots = get_available_slots(self.service, self.target_monday)
        starts = [s.start_str for s in slots]
        # 12:00 cabe porque 12:00 + 60m = 13:00 (fin de turno), 12:30 no cabe
        self.assertIn("09:00", starts)
        self.assertIn("12:00", starts)
        self.assertNotIn("12:30", starts)

        # Cita confirmada 09:00 - 10:00 con 15m descanso bloquea hasta las 10:15
        Appointment.objects.create(
            service=self.service,
            date=self.target_monday,
            start_time=time(9, 0),
            customer_name="Ana",
            customer_email="ana@test.cl",
            customer_phone="+56911111111",
            status=Appointment.Status.CONFIRMED,
        )
        slots_after = get_available_slots(self.service, self.target_monday)
        starts_after = [s.start_str for s in slots_after]
        self.assertNotIn("09:00", starts_after)
        self.assertNotIn("10:00", starts_after)
        self.assertIn("10:15", starts_after)

    def test_pending_payment_hold_blocks_until_15_min_expiration(self):
        now = timezone.now()
        appt = Appointment.objects.create(
            service=self.service,
            date=self.target_monday,
            start_time=time(9, 0),
            customer_name="Pedro",
            customer_email="pedro@test.cl",
            customer_phone="+56922222222",
            status=Appointment.Status.PENDING_PAYMENT,
            expires_at=now + timedelta(minutes=15),
        )
        # Mientras no expira, 09:00 no está disponible
        self.assertFalse(is_slot_available(self.service, self.target_monday, time(9, 0), now=now))

        # Una vez pasados los 15 minutos, el bloque vuelve a estar disponible automáticamente
        after_expiry = now + timedelta(minutes=16)
        self.assertTrue(
            is_slot_available(self.service, self.target_monday, time(9, 0), now=after_expiry)
        )
        appt.refresh_from_db()

    def test_blocked_slot_partial_and_full_day(self):
        BlockedSlot.objects.create(
            start_date=self.target_monday,
            is_full_day=False,
            start_time=time(10, 0),
            end_time=time(11, 30),
            reason="Médico",
        )
        # 09:00 a 10:00 cabe justo antes del bloqueo 10:00-11:30; 09:30 choca; 11:30 cabe después
        self.assertTrue(is_slot_available(self.service, self.target_monday, time(9, 0)))
        self.assertFalse(is_slot_available(self.service, self.target_monday, time(9, 30)))
        self.assertTrue(is_slot_available(self.service, self.target_monday, time(11, 30)))

        # Bloqueo día completo deja 0 bloques
        BlockedSlot.objects.create(
            start_date=self.target_monday,
            is_full_day=True,
            reason="Feriado",
        )
        self.assertEqual(get_available_slots(self.service, self.target_monday), [])

