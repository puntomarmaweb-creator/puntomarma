"""URL configuration for Punto Marma."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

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

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

