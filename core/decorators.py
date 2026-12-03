
from functools import wraps

from django.contrib import messages
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.shortcuts import redirect


def is_admin(user):
    """Check whether the logged-in user is an administrator."""
    return user.is_authenticated and (
        user.is_staff or user.is_superuser
    )


def is_distributor(user):
    """Check whether the user belongs to the Distributor group."""
    return (
        user.is_authenticated
        and user.groups.filter(name="Distributor").exists()
        and not user.is_staff
        and not user.is_superuser
    )


def admin_required(view_func):
    """Allow only Admin users to access the view."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):

        if not request.user.is_authenticated:
            return redirect("admin_login")

        if not is_admin(request.user):
            messages.error(
                request,
                "You are not authorized to access the Admin section."
            )
            return redirect("distributor_dashboard")

        return view_func(request, *args, **kwargs)

    return wrapper


def distributor_required(view_func):
    """Allow only Distributor users to access the view."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):

        if not request.user.is_authenticated:
            return redirect("distributor_login")

        if not is_distributor(request.user):
            messages.error(
                request,
                "You are not authorized to access the Distributor section."
            )
            return redirect("admin_dashboard")

        return view_func(request, *args, **kwargs)

    return wrapper
