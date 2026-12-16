from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse

from core.utils import format_clp, generate_unique_slug


class ProductQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def available(self):
        return self.filter(is_active=True, stock__gt=0)


class Product(models.Model):
    name = models.CharField("Nombre", max_length=180)
    slug = models.SlugField("Slug URL", max_length=200, unique=True, blank=True)
    description = models.TextField("Descripción")
    price = models.IntegerField(
        "Precio (CLP)",
        validators=[MinValueValidator(0)],
        help_text="Monto entero en pesos chilenos, sin decimales (ej: 18900).",
    )
    stock = models.PositiveIntegerField("Stock disponible", default=0)
    image = models.ImageField(
        "Imagen del producto",
        upload_to="shop/products/",
        blank=True,
        null=True,
    )
    is_active = models.BooleanField("Activo en tienda", default=True, db_index=True)
    is_featured = models.BooleanField("Destacado en portada", default=False)
    created_at = models.DateTimeField("Creado", auto_now_add=True)
    updated_at = models.DateTimeField("Actualizado", auto_now=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        verbose_name = "Producto"
        verbose_name_plural = "Productos"
        ordering = ["-is_featured", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.formatted_price})"

    @property
    def formatted_price(self) -> str:
        return format_clp(self.price)

    @property
    def in_stock(self) -> bool:
        return self.is_active and self.stock > 0

    def can_fulfill(self, quantity: int) -> bool:
        return self.is_active and quantity > 0 and self.stock >= quantity

    def clean(self):
        super().clean()
        if self.price is not None and self.price < 0:
            raise ValidationError({"price": "El precio en CLP no puede ser negativo."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("shop:detail", kwargs={"slug": self.slug})

