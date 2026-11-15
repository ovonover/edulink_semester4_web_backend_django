from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden

from .models import is_portal_admin


def admin_required(view_func):
    """Allow only users with the ADMIN role (or superusers). Anonymous users go to login."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if is_portal_admin(request.user):
            return view_func(request, *args, **kwargs)
        return HttpResponseForbidden("Admin access required.")

    return wrapper


def customer_required(view_func):
    """Allow only logged-in users with the CUSTOMER role. Anonymous users go to login."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        profile = getattr(request.user, "profile", None)
        if profile is not None and profile.role == "CUSTOMER":
            return view_func(request, *args, **kwargs)
        return HttpResponseForbidden("Customer access required.")

    return wrapper
