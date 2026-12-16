from django import template

from core.utils import format_clp

register = template.Library()


@register.filter(name="clp")
def clp_filter(value) -> str:
    """Uso en templates: {{ product.price|clp }} -> $24.900"""
    try:
        return format_clp(int(value))
    except (TypeError, ValueError):
        return "$0"

