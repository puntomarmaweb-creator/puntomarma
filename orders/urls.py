from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("checkout/", views.checkout_view, name="checkout"),
    path("<uuid:order_uuid>/", views.order_detail, name="detail"),
]

