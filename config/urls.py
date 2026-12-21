"""URL configuration for Punto Marma."""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path("", include("core.urls")),
    path("blog/", include("blog.urls")),
    path("tienda/", include("shop.urls")),
    path("agendar/", include("booking.urls")),
    path("orden/", include("orders.urls")),
    path("pagos/", include("payments.urls")),
    path("mi-panel/", include("panel.urls")),
    # /admin/ técnico de respaldo (la operación diaria ocurre 100% en /mi-panel/)
    path("admin/", admin.site.urls),
]

if settings.DEBUG or getattr(settings, "SERVE_MEDIA", False):
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
