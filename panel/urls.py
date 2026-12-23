from django.urls import path

from . import views

app_name = "panel"

urlpatterns = [
    path("login/", views.panel_login, name="login"),
    path("salir/", views.panel_logout, name="logout"),
    path("guia/", views.panel_guide, name="guide"),
    path("", views.dashboard, name="dashboard"),
    # 1. Blog
    path("blog/", views.post_list, name="post_list"),
    path("blog/nuevo/", views.post_create, name="post_create"),
    path("blog/subir-imagen/", views.post_upload_image, name="post_upload_image"),
    path("blog/<int:pk>/editar/", views.post_edit, name="post_edit"),
    path("blog/<int:pk>/estado/", views.post_toggle_status, name="post_toggle_status"),
    path("blog/<int:pk>/eliminar/", views.post_delete, name="post_delete"),
    # 2. Productos y Ventas
    path("productos/", views.product_list, name="product_list"),
    path("productos/nuevo/", views.product_create, name="product_create"),
    path("productos/<int:pk>/editar/", views.product_edit, name="product_edit"),
    path("productos/<int:pk>/stock/", views.product_adjust_stock, name="product_adjust_stock"),
    path("productos/<int:pk>/activo/", views.product_toggle_active, name="product_toggle_active"),
    path("productos/<int:pk>/eliminar/", views.product_delete, name="product_delete"),
    path("ventas/", views.order_list, name="order_list"),
    path("ventas/<int:pk>/", views.order_detail_panel, name="order_detail"),
    path("ventas/<int:pk>/entrega/", views.order_update_fulfillment, name="order_update_fulfillment"),
    path("ventas/<int:pk>/confirmar-pago/", views.order_confirm_manual, name="order_confirm_manual"),
    path("ventas/<int:pk>/cancelar/", views.order_cancel_panel, name="order_cancel"),
    # 3. Horario Disponible y Agendamientos
    path("agendamientos/", views.appointment_list, name="appointment_list"),
    path("agendamientos/<int:pk>/estado/", views.appointment_change_status, name="appointment_change_status"),
    path("horario/", views.schedule_manage, name="schedule"),
    path("horario/semanal/<int:pk>/toggle/", views.weekly_slot_toggle, name="weekly_slot_toggle"),
    path("horario/semanal/<int:pk>/eliminar/", views.weekly_slot_delete, name="weekly_slot_delete"),
    path("horario/bloqueos/<int:pk>/eliminar/", views.blocked_slot_delete, name="blocked_slot_delete"),
    path("servicios/", views.service_list, name="service_list"),
    path("servicios/nuevo/", views.service_create, name="service_create"),
    path("servicios/<int:pk>/editar/", views.service_edit, name="service_edit"),
    path("servicios/<int:pk>/activo/", views.service_toggle_active, name="service_toggle_active"),
]

