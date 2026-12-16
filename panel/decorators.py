from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import render


def panel_staff_required(view_func):
    """Exige sesión iniciada (`@login_required`) y permiso de staff/administradora."""

    @login_required(login_url="panel:login")
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_active and (request.user.is_staff or request.user.is_superuser)):
            return render(request, "panel/forbidden.html", status=403)
        return view_func(request, *args, **kwargs)

    return _wrapped

