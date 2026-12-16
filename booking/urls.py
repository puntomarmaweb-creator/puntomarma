from django.urls import path

from . import views

app_name = "booking"

urlpatterns = [
    path("", views.booking_page, name="page"),
    path("bloques/", views.available_slots_partial, name="slots_partial"),
]

