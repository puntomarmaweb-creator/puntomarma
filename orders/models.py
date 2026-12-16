import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.utils import format_clp


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendiente de pago"
        PAID = "PAID", "Pagada"
        CANCELLED = "CANCELLED", "Cancelada"
        EXPIRED = "EXPIRED", "Expirada"

    class FulfillmentStatus(models.TextChoices):
        PENDING_FULFILLMENT = "PENDING_FULFILLMENT", "Pendiente de entrega"
        PREPARING = "PREPARING", "En preparación"
        SHIPPED_OR_DELIVERED = "SHIPPED_OR_DELIVERED", "Enviado / Entregado"

    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True, db_index=True)
    customer_name = models.CharField("Nombre completo", max_length=150)
    customer_email = models.EmailField("Correo electrónico")
    customer_phone = models.CharField("Teléfono / WhatsApp", max_length=40)
    shipping_address = models.CharField(
        "Dirección de despacho o nota de retiro",
        max_length=280,
        blank=True,
    )
    notes = models.TextField("Observaciones", blank=True)

    total_amount = models.IntegerField(
        "Monto total (CLP)",
        default=0,
        validators=[MinValueValidator(0)],
    )
    status = models.CharField(
        "Estado de pago",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    fulfillment_status = models.CharField(
        "Estado de cumplimiento / despacho",
        max_length=30,
        choices=FulfillmentStatus.choices,
        blank=True,
        default="",
        db_index=True,
    )

    has_products = models.BooleanField("Incluye productos", default=False)
    has_appointments = models.BooleanField("Incluye agendamientos", default=False)
    stock_deducted = models.BooleanField("Stock descontado", default=False)

    payment_provider = models.CharField("Proveedor de pago", max_length=30, blank=True, default="")
    payment_reference = models.CharField("Referencia de pago", max_length=140, blank=True, default="")
    paid_at = models.DateTimeField("Fecha de pago", blank=True, null=True)
    expires_at = models.DateTimeField("Expira pago", blank=True, null=True, db_index=True)

    created_at = models.DateTimeField("Creada", auto_now_add=True)
    updated_at = models.DateTimeField("Actualizada", auto_now=True)

    class Meta:
        verbose_name = "Orden"
        verbose_name_plural = "Órdenes"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.code} · {self.customer_name} ({self.formatted_total})"

    @property
    def code(self) -> str:
        if self.pk:
            return f"PM-{self.pk:04d}"
        return f"PM-{str(self.uuid)[:6].upper()}"

    @property
    def formatted_total(self) -> str:
        return format_clp(self.total_amount)

    @property
    def is_expired(self) -> bool:
        return (
            self.status == self.Status.PENDING
            and self.expires_at is not None
            and self.expires_at <= timezone.now()
        )

    @property
    def is_payable(self) -> bool:
        return self.status == self.Status.PENDING and not self.is_expired

    def recalculate_totals(self, save: bool = True) -> int:
        items = list(self.items.all())
        total = sum(item.subtotal for item in items)
        has_prod = any(item.item_type == OrderItem.ItemType.PRODUCT for item in items)
        has_appt = any(item.item_type == OrderItem.ItemType.APPOINTMENT for item in items)
        self.total_amount = total
        self.has_products = has_prod
        self.has_appointments = has_appt
        if has_prod and not self.fulfillment_status:
            self.fulfillment_status = self.FulfillmentStatus.PENDING_FULFILLMENT
        elif not has_prod:
            self.fulfillment_status = ""
        if save:
            self.save(
                update_fields=[
                    "total_amount",
                    "has_products",
                    "has_appointments",
                    "fulfillment_status",
                    "updated_at",
                ]
            )
        return total

    def get_absolute_url(self) -> str:
        return reverse("orders:detail", kwargs={"order_uuid": self.uuid})


class OrderItem(models.Model):
    class ItemType(models.TextChoices):
        PRODUCT = "PRODUCT", "Producto"
        APPOINTMENT = "APPOINTMENT", "Agendamiento"

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Orden",
    )
    item_type = models.CharField("Tipo de ítem", max_length=20, choices=ItemType.choices)
    product = models.ForeignKey(
        "shop.Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
        verbose_name="Producto",
    )
    appointment = models.ForeignKey(
        "booking.Appointment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
        verbose_name="Agendamiento",
    )
    title = models.CharField("Descripción del ítem", max_length=240)
    unit_price = models.IntegerField("Precio unitario (CLP)", validators=[MinValueValidator(0)])
    quantity = models.PositiveIntegerField("Cantidad", default=1, validators=[MinValueValidator(1)])
    subtotal = models.IntegerField("Subtotal (CLP)", validators=[MinValueValidator(0)])

    class Meta:
        verbose_name = "Ítem de orden"
        verbose_name_plural = "Ítems de orden"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.quantity}x {self.title} ({self.formatted_subtotal})"

    @property
    def formatted_unit_price(self) -> str:
        return format_clp(self.unit_price)

    @property
    def formatted_subtotal(self) -> str:
        return format_clp(self.subtotal)

    def clean(self):
        super().clean()
        if self.item_type == self.ItemType.PRODUCT and not self.product and not self.pk:
            raise ValidationError("Un ítem de tipo producto requiere un producto asociado.")
        if self.item_type == self.ItemType.APPOINTMENT and not self.appointment and not self.pk:
            raise ValidationError("Un ítem de tipo agendamiento requiere una cita asociada.")

    def save(self, *args, **kwargs):
        self.subtotal = int(self.unit_price) * int(self.quantity)
        super().save(*args, **kwargs)

