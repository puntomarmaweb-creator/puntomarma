from django.contrib import admin

from .models import Appointment, BlockedSlot, Service, WeeklyAvailability


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "duration_minutes", "buffer_minutes", "price", "is_active")
    list_filter = ("is_active",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(WeeklyAvailability)
class WeeklyAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("weekday", "start_time", "end_time", "is_active")
    list_filter = ("weekday", "is_active")


@admin.register(BlockedSlot)
class BlockedSlotAdmin(admin.ModelAdmin):
    list_display = ("start_date", "end_date", "is_full_day", "start_time", "end_time", "reason")


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("date", "start_time", "end_time", "service", "customer_name", "status")
    list_filter = ("status", "date")
    search_fields = ("customer_name", "customer_email", "customer_phone")

