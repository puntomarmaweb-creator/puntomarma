from django.urls import path

from . import views

app_name = "shop"

urlpatterns = [
    path("", views.product_list, name="list"),
    path("carrito/", views.cart_detail, name="cart_detail"),
    path("carrito/agregar/<int:product_id>/", views.cart_add, name="cart_add"),
    path("carrito/actualizar/<int:product_id>/", views.cart_update, name="cart_update"),
    path("carrito/quitar/<int:product_id>/", views.cart_remove, name="cart_remove"),
    path("<slug:slug>/", views.product_detail, name="detail"),
]
