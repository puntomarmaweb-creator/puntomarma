from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("iniciar/<uuid:order_uuid>/", views.start_payment, name="start"),
    path("simulador/<uuid:order_uuid>/", views.mock_gateway_view, name="mock_gateway"),
    path("webhook/<str:provider>/", views.payment_webhook, name="webhook"),
]

