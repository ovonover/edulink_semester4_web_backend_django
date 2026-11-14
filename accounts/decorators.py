from functools import wraps
from django.http import HttpResponseForbidden


def admin_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if (
            request.user.is_authenticated
            and hasattr(request.user, "profile")
            and request.user.profile.role == "ADMIN"
        ):
            return view_func(request, *args, **kwargs)

        return HttpResponseForbidden("Admin access required.")

    return wrapper


def customer_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if (
            request.user.is_authenticated
            and hasattr(request.user, "profile")
            and request.user.profile.role == "CUSTOMER"
        ):
            return view_func(request, *args, **kwargs)

        return HttpResponseForbidden("Customer access required.")

    return wrapper