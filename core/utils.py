"""Utilidades transversales: formato moneda CLP y slugs únicos."""
from django.db import models
from django.utils.text import slugify


def format_clp(amount: int | float | None) -> str:
    """Formatea un monto entero en pesos chilenos sin decimales (ej: $35.000)."""
    if amount is None:
        return "$0"
    value = int(round(amount))
    sign = "-" if value < 0 else ""
    formatted = f"{abs(value):,}".replace(",", ".")
    return f"{sign}${formatted}"


def generate_unique_slug(
    instance: models.Model,
    source_text: str,
    slug_field: str = "slug",
    max_length: int = 180,
) -> str:
    """Genera un slug único en el modelo evitando colisiones (ej: masaje-marma, masaje-marma-2)."""
    base_slug = slugify(source_text)[: max_length - 8] or "item"
    model_cls = instance.__class__
    candidate = base_slug
    counter = 2
    qs = model_cls._default_manager.all()
    if instance.pk:
        qs = qs.exclude(pk=instance.pk)
    while qs.filter(**{slug_field: candidate}).exists():
        suffix = f"-{counter}"
        candidate = f"{base_slug[: max_length - len(suffix)]}{suffix}"
        counter += 1
    return candidate

