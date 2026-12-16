from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from core.utils import format_clp, generate_unique_slug


class ServiceQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class Service(models.Model):
    name = models.CharField("Nombre del masaje / terapia", max_length=180)
    slug = models.SlugField("Slug URL", max_length=200, unique=True, blank=True)
    description = models.TextField("Descripción")
    duration_minutes = models.PositiveIntegerField(
        "Duración (minutos)",
        default=60,
        validators=[MinValueValidator(10)],
    )
    buffer_minutes = models.PositiveIntegerField(
        "Descanso entre citas (minutos)",
        default=15,
        help_text="Minutos libres posteriores antes de permitir la siguiente cita.",
    )
    price = models.IntegerField(
        "Precio (CLP)",
        validators=[MinValueValidator(0)],
        help_text="Monto entero en pesos chilenos, sin decimales (ej: 35000).",
    )
    image = models.ImageField(
        "Imagen del servicio",
        upload_to="booking/services/",
        blank=True,
        null=True,
    )
    is_active = models.BooleanField("Activo para agendar", default=True, db_index=True)
    is_featured = models.BooleanField("Destacado en portada", default=True)
    created_at = models.DateTimeField("Creado", auto_now_add=True)
    updated_at = models.DateTimeField("Actualizado", auto_now=True)

    objects = ServiceQuerySet.as_manager()

    class Meta:
        verbose_name = "Servicio terapéutico"
        verbose_name_plural = "Servicios terapéuticos"
        ordering = ["-is_featured", "price", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.duration_minutes} min · {self.formatted_price})"

    @property
    def formatted_price(self) -> str:
        return format_clp(self.price)

    @property
    def total_cycle_minutes(self) -> int:
        return self.duration_minutes + self.buffer_minutes

    def clean(self):
        super().clean()
        if self.duration_minutes is not None and self.duration_minutes < 10:
            raise ValidationError({"duration_minutes": "La duración mínima es de 10 minutos."})
        if self.price is not None and self.price < 0:
            raise ValidationError({"price": "El precio en CLP no puede ser negativo."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
        super().save(*args, **kwargs)


class WeeklyAvailability(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Lunes"
        TUESDAY = 1, "Martes"
        WEDNESDAY = 2, "Miércoles"
        THURSDAY = 3, "Jueves"
        FRIDAY = 4, "Viernes"
        SATURDAY = 5, "Sábado"
        SUNDAY = 6, "Domingo"

    weekday = models.IntegerField(
        "Día de la semana",
        choices=Weekday.choices,
        db_index=True,
    )
    start_time = models.TimeField("Hora inicio")
    end_time = models.TimeField("Hora término")
    is_active = models.BooleanField("Activo", default=True, db_index=True)

    class Meta:
        verbose_name = "Franja horaria semanal"
        verbose_name_plural = "Franjas horarias semanales"
        ordering = ["weekday", "start_time"]

    def __str__(self) -> str:
        status_txt = "" if self.is_active else " (inactivo)"
        return (
            f"{self.get_weekday_display()} "
            f"{self.start_time.strftime('%H:%M')} - {self.end_time.strftime('%H:%M')}{status_txt}"
        )

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "La hora de término debe ser posterior a la hora de inicio."})

        if self.is_active and self.start_time and self.end_time and self.weekday is not None:
            overlapping = WeeklyAvailability.objects.filter(
                weekday=self.weekday,
                is_active=True,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            )
            if self.pk:
                overlapping = overlapping.exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(
                    "Esta franja se superpone con otro tramo activo configurado para el mismo día."
                )


class BlockedSlot(models.Model):
    start_date = models.DateField("Fecha inicio", db_index=True)
    end_date = models.DateField(
        "Fecha término",
        blank=True,
        null=True,
        db_index=True,
        help_text="Dejar en blanco o igual a fecha inicio para un solo día.",
    )
    is_full_day = models.BooleanField("Día(s) completo(s)", default=False)
    start_time = models.TimeField("Hora inicio", blank=True, null=True)
    end_time = models.TimeField("Hora término", blank=True, null=True)
    reason = models.CharField("Motivo (opcional)", max_length=200, blank=True)
    created_at = models.DateTimeField("Creado", auto_now_add=True)

    class Meta:
        verbose_name = "Bloqueo de horario"
        verbose_name_plural = "Bloqueos de horario"
        ordering = ["start_date", "start_time"]

    def __str__(self) -> str:
        end_d = self.end_date or self.start_date
        date_part = (
            self.start_date.strftime("%d/%m/%Y")
            if end_d == self.start_date
            else f"{self.start_date.strftime('%d/%m/%Y')} al {end_d.strftime('%d/%m/%Y')}"
        )
        if self.is_full_day or not (self.start_time and self.end_time):
            time_part = "Día completo"
        else:
            time_part = f"{self.start_time.strftime('%H:%M')} - {self.end_time.strftime('%H:%M')}"
        reason_part = f" · {self.reason}" if self.reason else ""
        return f"{date_part} ({time_part}){reason_part}"

    def applies_to_date(self, target_date) -> bool:
        effective_end = self.end_date or self.start_date
        return self.start_date <= target_date <= effective_end

    def clean(self):
        super().clean()
        if not self.end_date and self.start_date:
            self.end_date = self.start_date
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "La fecha de término no puede ser anterior a la fecha de inicio."})

        if self.is_full_day:
            self.start_time = None
            self.end_time = None
        else:
            if not self.start_time and not self.end_time:
                self.is_full_day = True
            elif not self.start_time or not self.end_time:
                raise ValidationError("Indica hora de inicio y hora de término, o marca día completo.")
            elif self.end_time <= self.start_time:
                raise ValidationError({"end_time": "La hora de término debe ser posterior a la de inicio."})

    def save(self, *args, **kwargs):
        if not self.end_date and self.start_date:
            self.end_date = self.start_date
        if self.is_full_day:
            self.start_time = None
            self.end_time = None
        elif not self.start_time and not self.end_time:
            self.is_full_day = True
        super().save(*args, **kwargs)


class AppointmentQuerySet(models.QuerySet):
    def active_for_date(self, target_date, now=None):
        """Retorna citas que ocupan horario en una fecha (confirmadas, realizadas o en pago vigente)."""
        now = now or timezone.now()
        return self.filter(date=target_date).filter(
            models.Q(status__in=[Appointment.Status.CONFIRMED, Appointment.Status.COMPLETED])
            | models.Q(status=Appointment.Status.PENDING_PAYMENT, expires_at__gt=now)
        )


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "PENDING_PAYMENT", "Pendiente de pago"
        CONFIRMED = "CONFIRMED", "Confirmada"
        CANCELLED = "CANCELLED", "Cancelada"
        COMPLETED = "COMPLETED", "Realizada"

    service = models.ForeignKey(
        Service,
        on_delete=models.PROTECT,
        related_name="appointments",
        verbose_name="Servicio",
    )
    date = models.DateField("Fecha", db_index=True)
    start_time = models.TimeField("Hora inicio")
    end_time = models.TimeField("Hora término", blank=True)
    buffer_minutes = models.PositiveIntegerField("Minutos de descanso", default=15)
    price_snapshot = models.IntegerField(
        "Precio (CLP)",
        default=0,
        validators=[MinValueValidator(0)],
    )

    customer_name = models.CharField("Nombre del cliente", max_length=150)
    customer_email = models.EmailField("Correo electrónico")
    customer_phone = models.CharField("Teléfono / WhatsApp", max_length=40)
    notes = models.TextField("Notas o motivo de consulta", blank=True)

    status = models.CharField(
        "Estado",
        max_length=25,
        choices=Status.choices,
        default=Status.PENDING_PAYMENT,
        db_index=True,
    )
    expires_at = models.DateTimeField(
        "Expiración reserva temporal",
        blank=True,
        null=True,
        db_index=True,
    )
    created_at = models.DateTimeField("Creado", auto_now_add=True)
    updated_at = models.DateTimeField("Actualizado", auto_now=True)

    objects = AppointmentQuerySet.as_manager()

    class Meta:
        verbose_name = "Agendamiento"
        verbose_name_plural = "Agendamientos"
        ordering = ["date", "start_time"]
        indexes = [
            models.Index(fields=["date", "status"]),
        ]

    def __str__(self) -> str:
        return (
            f"{self.date.strftime('%d/%m/%Y')} {self.start_time.strftime('%H:%M')} · "
            f"{self.service.name} ({self.customer_name})"
        )

    @property
    def formatted_price(self) -> str:
        return format_clp(self.price_snapshot or self.service.price)

    @property
    def is_expired_hold(self) -> bool:
        return (
            self.status == self.Status.PENDING_PAYMENT
            and self.expires_at is not None
            and self.expires_at <= timezone.now()
        )

    @property
    def effective_end_with_buffer(self) -> time:
        base_dt = datetime.combine(self.date, self.end_time)
        buffered_dt = base_dt + timedelta(minutes=self.buffer_minutes)
        if buffered_dt.date() > self.date:
            return time(23, 59, 59)
        return buffered_dt.time()

    def compute_end_time(self) -> time:
        start_dt = datetime.combine(self.date, self.start_time)
        end_dt = start_dt + timedelta(minutes=self.service.duration_minutes)
        if end_dt.date() > self.date and end_dt.time() != time(0, 0):
            raise ValidationError({"start_time": "El horario seleccionado excede el fin del día."})
        if end_dt.date() > self.date and end_dt.time() == time(0, 0):
            return time(23, 59)
        return end_dt.time()

    def clean(self):
        super().clean()
        if self.service_id and self.date and self.start_time and not self.end_time:
            self.end_time = self.compute_end_time()
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "La hora de término debe ser posterior a la de inicio."})

    def save(self, *args, **kwargs):
        if self.service_id:
            if not self.end_time and self.date and self.start_time:
                self.end_time = self.compute_end_time()
            if not self.pk and self.price_snapshot == 0:
                self.price_snapshot = self.service.price
                self.buffer_minutes = self.service.buffer_minutes
        super().save(*args, **kwargs)

