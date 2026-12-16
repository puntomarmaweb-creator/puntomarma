from django import template
from django.utils.safestring import mark_safe

from blog.sanitizers import sanitize_blog_html

register = template.Library()


@register.filter(name="blog_html")
def blog_html_filter(value: str) -> str:
    """Renderiza el contenido enriquecido del artículo sanitizado de forma segura."""
    return mark_safe(sanitize_blog_html(value or ""))

