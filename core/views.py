import secrets
from datetime import timedelta
from xml.parsers.expat import errors
from django.contrib import messages
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
)
import re
import os
import json
import base64
import qrcode
import cv2
import numpy as np
from PIL import Image
import cv2
import numpy as np
import json
from PIL import Image
from .qr_utils import decode_qr_image
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import DateField, DateTimeField
from rest_framework import generics
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from .forms import InvoiceReportFilterForm
from .serializers import CustomerRegistrationSerializer
from .api_permissions import IsDistributor
from django.shortcuts import render
from datetime import datetime
from django.contrib.auth.decorators import login_required, user_passes_test
from django.template.loader import render_to_string
from django.db.models import Count, Prefetch
from django.conf import settings
from django.contrib.staticfiles import finders
from io import BytesIO
from urllib.parse import urlparse
from django.http import HttpResponse, HttpResponseForbidden
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import get_template
from xhtml2pdf import pisa
from .models import Invoice
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.views.decorators.cache import never_cache
from django.shortcuts import render
from django.contrib.auth.decorators import user_passes_test
from django.core.paginator import Paginator
from django.db.models.deletion import ProtectedError
from django.db.models import Q
from django.db.models import Q, Count
from django.db.models import Count
from .models import Customer
from django.core.validators import validate_email
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import request
from .decorators import admin_required, distributor_required
from django.shortcuts import render
from .models import Product
from .forms import ProductForm, ProductUpdateForm, CustomerForm
from django.shortcuts import render, redirect, get_object_or_404
from django.shortcuts import get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count, Avg
from .models import Invoice, Product, Customer
from django.utils.dateparse import parse_date
from django.http import HttpResponseForbidden
from django.contrib.auth.hashers import make_password, check_password
from django.core.mail import send_mail
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST
from functools import wraps
from .models import DistributorProfile
from django.contrib.auth.models import Group
from .models import Customer
from django.db.models import Max
from .models import Invoice, InvoiceItem, Customer, Product
from .models import Customer, Product, Invoice
from decimal import Decimal, InvalidOperation
from .models import PasswordResetOTP
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from .models import DistributorProfile
from decimal import Decimal,InvalidOperation
from .forms import InvoiceForm, InvoiceItemFormSet
from django.utils.http import url_has_allowed_host_and_scheme
from django.urls import reverse
from core.decorators import admin_required, distributor_required
from .validators import (
    normalize_full_name,
    normalize_mobile,
    validate_confirm_password,
    validate_full_name,
    validate_mobile,
    validate_new_password,
)

User = get_user_model()

def generate_otp():
    """Generate a secure six-digit OTP."""
    return f"{secrets.randbelow(1_000_000):06d}"


def create_otp_for_user(user, request):
    now = timezone.now()
    otp = generate_otp()

    # Invalidate previous unused OTPs.
    PasswordResetOTP.objects.filter(
        user=user,
        is_used=False,
    ).update(is_used=True)

    # Store the OTP as a hash in the database.
    record = PasswordResetOTP.objects.create(
        user=user,
        otp_hash=make_password(otp),
        expires_at=now + timedelta(minutes=5),
        last_sent_at=now,
    )

    # Store only the record ID in the session.
    request.session["password_reset_otp_id"] = record.pk
    request.session.pop("password_reset_verified", None)

    # Development testing only: show OTP in the VS Code terminal.
    print(
        f"\n[BillFlow DEV OTP] Email={user.email} | "
        f"OTP={otp} | Expires at={record.expires_at}\n",
        flush=True,
    )

    return record

# ---------------- HOME PAGE ----------------

def home(request):
    return render(request, 'home.html')


# ---------------- ROLE CHECKS ----------------

def is_admin(user):
    return user.is_authenticated and user.is_active and user.is_staff


def is_distributor(user):
    return (
        user.is_authenticated
        and user.is_active
        and user.groups.filter(name='Distributor').exists()
    )


def forgot_password(request):
    notice = ""
    error = ""
    template_name = "forgot_password.html"

    if request.method == "POST":
        action = request.POST.get("action", "")

        # Step 1: Request an OTP
        if action == "request_otp":
            email = request.POST.get("email", "").strip()

            user = User.objects.filter(
                email__iexact=email,
                is_active=True,
            ).first()

            notice = (
                "If an active account uses that email, an OTP "
                "has been generated. Check the VS Code terminal."
            )

            if user:
                create_otp_for_user(user, request)
                template_name = "reset_password.html"

        # Step 2: Resend an OTP
        elif action == "resend_otp":
            template_name = "reset_password.html"
            otp_id = request.session.get("password_reset_otp_id")

            record = PasswordResetOTP.objects.filter(
                pk=otp_id,
                is_used=False,
                is_verified=False,
                user__is_active=True,
            ).first() if otp_id else None

            if not record:
                error = "Please request an OTP first."
                template_name = "forgot_password.html"
            else:
                seconds_passed = (
                    timezone.now() - record.last_sent_at
                ).total_seconds()

                if seconds_passed < 60:
                    wait = int(60 - seconds_passed)
                    error = (
                        f"Please wait {wait} seconds before resending."
                    )
                else:
                    create_otp_for_user(record.user, request)
                    notice = (
                        "A new OTP was generated. "
                        "Check the VS Code terminal."
                    )

        # Step 3: Verify the OTP
        elif action == "verify_otp":
            template_name = "reset_password.html"
            code = request.POST.get("otp", "").strip()
            otp_id = request.session.get("password_reset_otp_id")

            record = PasswordResetOTP.objects.filter(
                pk=otp_id,
                is_used=False,
                user__is_active=True,
            ).first() if otp_id else None

            if not record:
                error = "Please request a new OTP."
            elif timezone.now() >= record.expires_at:
                record.is_used = True
                record.save(update_fields=["is_used"])
                error = "OTP expired. Please request a new OTP."
            elif record.is_verified:
                notice = "OTP already verified. You can reset your password."
            elif record.attempts >= 5:
                record.is_used = True
                record.save(update_fields=["is_used"])
                error = "Too many attempts. Please request a new OTP."
            else:
                record.attempts += 1
                record.save(update_fields=["attempts"])

                if (
                    len(code) == 6
                    and code.isdigit()
                    and check_password(code, record.otp_hash)
                ):
                    record.is_verified = True
                    record.save(update_fields=["is_verified"])
                    request.session["password_reset_verified"] = record.pk
                    notice = "OTP verified successfully."
                else:
                    error = "Invalid OTP. Please try again."

        # Step 4: Reset the password
        elif action == "reset_password":
            template_name = "reset_password.html"
            otp_id = request.session.get("password_reset_verified")

            record = PasswordResetOTP.objects.filter(
                pk=otp_id,
                is_verified=True,
                is_used=False,
                user__is_active=True,
            ).first() if otp_id else None

            password = request.POST.get("new_password", "")
            confirm_password = request.POST.get("confirm_password", "")

            if not record:
                error = "Verify your OTP before resetting the password."
            elif timezone.now() >= record.expires_at:
                record.is_used = True
                record.save(update_fields=["is_used"])
                request.session.pop("password_reset_verified", None)
                error = "OTP expired. Please request a new one."
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                try:
                    validate_password(password, user=record.user)
                except ValidationError as exc:
                    error = " ".join(exc.messages)
                else:
                    user = record.user
                    user.set_password(password)
                    user.save(update_fields=["password"])

                    record.is_used = True
                    record.save(update_fields=["is_used"])

                    request.session.pop("password_reset_otp_id", None)
                    request.session.pop("password_reset_verified", None)

                    messages.success(
                        request,
                        "Password reset successfully. Please log in.",
                    )

                    return redirect(
                        "admin_login" if user.is_staff
                        else "distributor_login"
                    )

        else:
            error = "Invalid request. Please try again."

    return render(
        request,
        template_name,
        {
            "notice": notice,
            "error": error,
            # Tells the shared templates to use this step-by-step
            # flow instead of the separate admin recovery pages.
            "flow": "account",
            "otp_verified": bool(
                request.session.get("password_reset_verified")
            ),
        },
    )


# ---------------- ADMIN LOGIN ----------------


def admin_login(request):

    if request.user.is_authenticated and request.user.is_staff:
        return redirect('admin_dashboard')

    if request.method == 'POST':

        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None and user.is_staff:
            auth_login(request, user)
            request.session.set_expiry(0)

            messages.success(request, "Admin login successful!")
            return redirect('admin_dashboard')

        messages.error(
            request,
            "Invalid admin username or password."
        )

    return render(request, 'admin_login.html')

# ---------------- DISTRIBUTOR LOGIN ----------------


def distributor_login(request):

    if request.user.is_authenticated:
        if not request.user.is_staff and request.user.groups.filter(
            name='Distributor'
        ).exists():
            return redirect('distributor_dashboard')

    if request.method == 'POST':

        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:

            is_distributor = (
                not user.is_staff and
                user.groups.filter(name='Distributor').exists()
            )

            if is_distributor:
                auth_login(request, user)
                request.session.set_expiry(0)

                messages.success(
                    request,
                    "Distributor login successful!"
                )

                return redirect('distributor_dashboard')

        messages.error(
            request,
            "Invalid distributor username or password."
        )

    return render(request, 'distributor_login.html')


@login_required(login_url="distributor_login")
@distributor_required
def distributor_profile(request):
    # Only distributors can access this page
    if not request.user.groups.filter(name="Distributor").exists():
        return redirect("distributor_login")

    try:
        profile = request.user.distributor_profile
    except DistributorProfile.DoesNotExist:
        profile = None

    return render(
        request,
        "distributor_profile.html",
        {
            "user": request.user,
            "profile": profile,
        },
    )

# ---------------- ADMIN DASHBOARD ----------------

@login_required(login_url='/admin-login/')
@never_cache
@admin_required
def admin_dashboard(request):

    if not request.user.is_staff:
        messages.error(
            request,
            'You are not authorized to access Admin Dashboard.'
        )
        return redirect('distributor_login')

    invoices = Invoice.objects.all()

    context = {
        "total_customers": Customer.objects.count(),
        "total_distributors": get_user_model().objects.filter(
            groups__name="Distributor",
            is_staff=False,
        ).distinct().count(),
        "total_products": Product.objects.count(),
        "total_invoices": invoices.count(),
        "total_revenue": (
            invoices.aggregate(total=Sum("grand_total"))["total"]
            or Decimal("0.00")
        ),
        "recent_customers": Customer.objects.order_by("-created_at")[:5],
    }

    return render(request, 'admin_dashboard.html', context)

# ---------------- DISTRIBUTOR DASHBOARD ----------------

@login_required(login_url='/distributor-login/')
@never_cache
@distributor_required
def distributor_dashboard(request):

    is_distributor = request.user.groups.filter(
        name='Distributor'
    ).exists()

    if not is_distributor or request.user.is_staff:
        messages.error(
            request,
            'You are not authorized to access Distributor Dashboard.'
        )
        return redirect('admin_login')

    my_customers = Customer.objects.filter(distributor=request.user)
    my_invoices = Invoice.objects.filter(distributor=request.user)

    context = {
        "my_customers": my_customers.count(),
        "total_products": Product.objects.filter(
         distributor=request.user
        ).count(),
        "my_invoices": my_invoices.count(),
        "my_sales": (
            my_invoices.aggregate(total=Sum("grand_total"))["total"]
            or Decimal("0.00")
        ),
        "recent_customers": my_customers.order_by("-created_at")[:5],
    }

    return render(request, 'distributor_dashboard.html', context)

@login_required(login_url="distributor_login")
def update_distributor_profile(request):
    # Only distributors can update their profile
    if not request.user.groups.filter(name="Distributor").exists():
        return redirect("distributor_login")

    try:
        profile = request.user.distributor_profile
    except DistributorProfile.DoesNotExist:
        messages.error(
            request,
            "Your distributor profile was not found. Please contact the administrator."
        )
        return redirect("distributor_dashboard")

    errors = {}
    values = {
        "name": request.user.get_full_name(),
        "email": request.user.email,
        "phone": profile.phone,
    }

    if request.method == "POST":
        name = normalize_full_name(request.POST.get("name", ""))
        email = request.POST.get("email", "").strip().lower()
        phone = normalize_mobile(request.POST.get("phone", ""))

        values = {
            "name": name,
            "email": email,
            "phone": phone,
        }

        User = request.user.__class__

        # Validate full name (same rules as registration)
        name_error = validate_full_name(name)
        if name_error:
            errors["name"] = name_error

        # Validate email
        if not email:
            errors["email"] = "Email address is required."
        else:
            try:
                validate_email(email)
            except ValidationError:
                errors["email"] = "Enter a valid email address."

        # Prevent duplicate email addresses
        if email and User.objects.filter(
            email__iexact=email
        ).exclude(pk=request.user.pk).exists():
            errors["email"] = "This email is already in use."

        # Validate mobile number (same rules as registration)
        phone_error = validate_mobile(phone)
        if phone_error:
            errors["phone"] = phone_error
        elif DistributorProfile.objects.filter(
            phone=phone
        ).exclude(pk=profile.pk).exists():
            errors["phone"] = "This mobile number is already in use."

        # Save only if all fields are valid
        if not errors:
            first_name, _, last_name = name.partition(" ")

            with transaction.atomic():
                request.user.first_name = first_name
                request.user.last_name = last_name
                request.user.email = email
                request.user.save(
                    update_fields=["first_name", "last_name", "email"]
                )

                profile.phone = phone
                profile.save(update_fields=["phone"])

            messages.success(request, "Your profile was updated successfully!")
            return redirect("distributor_profile")

    return render(
        request,
        "update_distributor_profile.html",
        {
            "errors": errors,
            "values": values,
        },
    )

def distributor_register(request):
    errors = {}
    values = {
        "name": "",
        "email": "",
        "phone": "",
    }

    if request.method == "POST":
        name = normalize_full_name(request.POST.get("name", ""))
        email = request.POST.get("email", "").strip().lower()
        phone = normalize_mobile(request.POST.get("phone", ""))
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")

        values = {
            "name": name,
            "email": email,
            "phone": phone,
        }

        User = get_user_model()

        # Validate full name
        name_error = validate_full_name(name)
        if name_error:
            errors["name"] = name_error

        # Validate email
        if not email:
            errors["email"] = "Email address is required."
        elif len(email) > 254:
            errors["email"] = "Email address is too long."
        else:
            try:
                validate_email(email)
            except ValidationError:
                errors["email"] = "Enter a valid email address."
            else:
                if User.objects.filter(email__iexact=email).exists():
                    errors["email"] = "This email is already registered."

        # Validate mobile number
        phone_error = validate_mobile(phone)
        if phone_error:
            errors["phone"] = phone_error
        elif DistributorProfile.objects.filter(phone=phone).exists():
            errors["phone"] = "This mobile number is already registered."

        # Validate password and confirmation
        password_error = validate_new_password(
            password,
            name=name,
            email=email,
            phone=phone,
        )
        if password_error:
            errors["password"] = password_error

        confirm_error = validate_confirm_password(password, confirm_password)
        if confirm_error:
            errors["confirm_password"] = confirm_error

        # Save only if all fields are valid
        if not errors:
            try:
                with transaction.atomic():
                    # Build a unique username from the email
                    base_username = re.sub(
                        r"[^a-zA-Z0-9_.@+-]",
                        "",
                        email.split("@")[0]
                    )[:140] or "distributor"

                    username = base_username
                    counter = 1

                    while User.objects.filter(
                        username=username
                    ).exists():
                        username = f"{base_username[:140]}{counter}"
                        counter += 1

                    # Create user with a securely hashed password
                    first_name, _, last_name = name.partition(" ")

                    user = User.objects.create_user(
                        username=username,
                        email=email,
                        first_name=first_name,
                        last_name=last_name,
                        password=password,
                        is_active=False,
                    )

                    # Store the phone number
                    DistributorProfile.objects.create(
                        user=user,
                        phone=phone,
                    )

                    # Assign the Distributor role
                    distributor_group, _ = Group.objects.get_or_create(
                        name="Distributor"
                    )
                    user.groups.add(distributor_group)

                    verification_token = signing.dumps(
                        {"user_id": user.pk, "email": user.email},
                        salt="core.distributor_email_verification",
                    )
                    verification_url = request.build_absolute_uri(
                        reverse(
                            "verify_distributor_email",
                            kwargs={"token": verification_token},
                        )
                    )
                    email_sent = send_mail(
                        subject="Verify your BillFlow email address",
                        message=(
                            f"Hello {first_name},\n\n"
                            "Please verify your email address to activate your "
                            "BillFlow distributor account. Open this link within "
                            "24 hours:\n\n"
                            f"{verification_url}\n\n"
                            "If you did not create this account, you can ignore "
                            "this email."
                        ),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=[email],
                        fail_silently=False,
                    )
                    if email_sent != 1:
                        raise RuntimeError("Email verification message was not sent.")

                messages.success(
                    request,
                    "Registration started. Check your email and follow the "
                    "verification link to activate your account."
                )
                return redirect("distributor_login")

            except Exception:
                # The transaction rolls back if saving or email delivery fails.
                errors["general"] = (
                    "Registration could not be completed. "
                    "Please check your details and try again."
                )

    return render(
        request,
        "distributor_register.html",
        {
            "errors": errors,
            "values": values,
        },
    )


def verify_distributor_email(request, token):
    """Activate a distributor account using its signed email link."""
    try:
        payload = signing.loads(
            token,
            salt="core.distributor_email_verification",
            max_age=60 * 60 * 24,
        )
        user = get_user_model().objects.get(
            pk=payload["user_id"],
            email__iexact=payload["email"],
            groups__name="Distributor",
        )
    except (signing.BadSignature, signing.SignatureExpired, KeyError,
            TypeError, ValueError, get_user_model().DoesNotExist):
        messages.error(
            request,
            "This verification link is invalid or has expired. You can request a new one below.",
        )
        return redirect("resend_distributor_verification")

    if not user.is_active:
        user.is_active = True
        user.save(update_fields=["is_active"])
        messages.success(
            request,
            "Email verified. Your account is active; you can now log in.",
        )
    else:
        messages.info(request, "This email address has already been verified.")

    return redirect("distributor_login")


def resend_distributor_verification(request):
    """Resend a verification link without revealing whether an email exists."""
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        user = get_user_model().objects.filter(
            email__iexact=email,
            is_active=False,
            groups__name="Distributor",
        ).first()

        if user:
            token = signing.dumps(
                {"user_id": user.pk, "email": user.email},
                salt="core.distributor_email_verification",
            )
            verification_url = request.build_absolute_uri(
                reverse("verify_distributor_email", kwargs={"token": token})
            )
            try:
                send_mail(
                    subject="Verify your BillFlow email address",
                    message=(
                        "Follow this link within 24 hours to activate your "
                        f"BillFlow distributor account:\n\n{verification_url}"
                    ),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[user.email],
                    fail_silently=False,
                )
            except Exception:
                # Keep the same public response to avoid exposing account state.
                pass

        messages.success(
            request,
            "If that address has a pending distributor account, a new "
            "verification email has been sent.",
        )
        return redirect("resend_distributor_verification")

    return render(request, "resend_distributor_verification.html")

@login_required(login_url="distributor_login")
def customer_add(request):
    is_admin = request.user.is_staff or request.user.is_superuser
    is_distributor_user = request.user.groups.filter(name="Distributor").exists()
    if not is_admin and not is_distributor_user:
        raise PermissionDenied

    form = CustomerForm(
        request.POST or None,
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():
        customer = form.save(commit=False)
        if not is_admin:
            # Never accept a distributor owner from posted form data.
            customer.distributor = request.user
        customer.save()
        messages.success(
            request,
            f"Customer '{customer.name}' was added successfully.",
        )
        return redirect("customer_add")

    return render(
        request,
        "customer_add.html",
        {"form": form, "is_admin": is_admin},
    )


@login_required
def customer_list(request):
    if request.user.is_staff:
        customers = Customer.objects.all()

    elif request.user.groups.filter(name="Distributor").exists():
        customers = Customer.objects.filter(distributor=request.user)

    else:
        raise PermissionDenied

    return render(
        request,
        "customer_list.html",
        {"customers": customers}
    )


@login_required
def customer_edit(request, customer_id):
    # Staff can edit any customer; other users can edit only their own.
    if request.user.is_staff:
        customer = get_object_or_404(Customer, id=customer_id)
    else:
        customer = get_object_or_404(
            Customer,
            id=customer_id,
            distributor=request.user
        )

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone", "").strip()
        gst_number = request.POST.get("gst_number", "").strip()
        address = request.POST.get("address", "").strip()
        city = request.POST.get("city", "").strip()
        state = request.POST.get("state", "").strip()
        postal_code = request.POST.get("postal_code", "").strip()

        # Required field validation
        if not all([name, email, phone, address, city, state, postal_code]):
            messages.error(request, "Please fill in all required fields.")
            return render(
                request, "customer_edit.html", {"customer": customer}
            )

        # Check whether another customer already uses this GST number
        if gst_number and Customer.objects.filter(
            gst_number=gst_number
        ).exclude(id=customer.id).exists():
            messages.error(
                request,
                "This GST number is already registered to another customer."
            )
            return render(
                request, "customer_edit.html", {"customer": customer}
            )

        # Update the existing record
        customer.name = name
        customer.email = email
        customer.phone = phone
        customer.gst_number = gst_number or None
        customer.address = address
        customer.city = city
        customer.state = state
        customer.postal_code = postal_code
        customer.save()

        messages.success(request, "Customer information updated successfully!")
        return redirect("customer_list")

    return render(
        request,
        "customer_edit.html",
        {"customer": customer}
    )


@login_required
@require_POST
def customer_delete(request, customer_id):
    # Staff can delete any customer.
    # Other users can delete only customers assigned to them.
    if request.user.is_staff:
        customer = get_object_or_404(Customer, id=customer_id)
    else:
        customer = get_object_or_404(
            Customer,
            id=customer_id,
            distributor=request.user
        )

    customer.delete()

    messages.success(
        request,
        "Customer deleted successfully."
    )

    # Return to the page the delete button was on (customer list or
    # dashboard), but only if it is a local URL.
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)

    return redirect("admin_dashboard" if request.user.is_staff else "customer_list")


from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import render, redirect

from .forms import ProductForm


def can_manage_products(user):
    return (
        user.is_authenticated
        and user.is_active
        and (
            user.is_staff
            or user.groups.filter(name="Distributor").exists()
        )
    )



@login_required
@user_passes_test(can_manage_products, login_url="/distributor-login/")
def add_product(request):
    if request.method == "POST":
        form = ProductForm(request.POST)

        if form.is_valid():
            product = form.save(commit=False)

            if not request.user.is_staff:
                product.distributor = request.user

            product.save()
            messages.success(request, "Product added successfully.")
            return redirect("product_list")

    else:
        form = ProductForm()

    return render(request, "product_add.html", {"form": form})


@login_required
@user_passes_test(can_manage_products, login_url="/distributor-login/")
def product_list(request):
    if request.user.is_staff:
        products = Product.objects.all()
    else:
        products = Product.objects.filter(distributor=request.user)

    search = request.GET.get("search", "").strip()

    if search:
        products = products.filter(
            Q(name__icontains=search) |
            Q(product_code__icontains=search)
        )

    paginator = Paginator(products.order_by("-id"), 10)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    context = {
        "products": page_obj,
        "page_obj": page_obj,
        "search": search,
        "total_products": products.count(),
    }

    return render(request, "product_list.html", context)


from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from .models import Product
from .forms import ProductUpdateForm



@login_required
@user_passes_test(can_manage_products, login_url="/distributor-login/")
def update_product(request, product_id):
    if request.user.is_staff:
        product = get_object_or_404(Product, id=product_id)
    else:
        product = get_object_or_404(
            Product,
            id=product_id,
            distributor=request.user
        )

    if request.method == "POST":
        form = ProductUpdateForm(request.POST, instance=product)

        if form.is_valid():
            form.save()
            messages.success(request, "Product updated successfully.")
            return redirect("product_list")

    else:
        form = ProductUpdateForm(instance=product)

    return render(
        request,
        "product_add.html",
        {"form": form, "product": product}
    )


@login_required
@user_passes_test(can_manage_products, login_url="/distributor-login/")
def delete_product(request, product_id):
    if request.user.is_staff:
        product = get_object_or_404(Product, id=product_id)
    else:
        product = get_object_or_404(
            Product,
            id=product_id,
            distributor=request.user
        )

    if request.method == "POST":
        product.delete()
        messages.success(request, "Product deleted successfully.")

    return redirect("product_list")


@login_required
def invoice_add(request):

    # Show invoice form
    if request.method == "GET":

        customers = Customer.objects.all()
        products = Product.objects.all()

        return render(request, "invoice_add.html", {
            "customers": customers,
            "products": products
        })

    # Save invoice when form is submitted
    if request.method == "POST":

        try:
            customer_id = request.POST.get("customer")

            product_ids = request.POST.getlist("product[]")
            quantities = request.POST.getlist("quantity[]")

            if not customer_id:
                messages.error(request, "Please select a customer.")
                return redirect("invoice_add")

            if not product_ids or len(product_ids) != len(quantities):
                messages.error(request, "Please add at least one valid product.")
                return redirect("invoice_add")

            customer = get_object_or_404(Customer, id=customer_id)

            # Make sure distributor can only invoice their own customers
            if not request.user.is_staff:
                if customer.distributor_id != request.user.id:
                    messages.error(request, "You cannot create an invoice for this customer.")
                    return redirect("invoice_add")

            invoice_rows = []
            subtotal = Decimal("0.00")
            gst_amount = Decimal("0.00")

            # Validate products and calculate totals before saving
            for product_id, quantity_value in zip(product_ids, quantities):

                if not product_id:
                    raise ValueError("Please select a product.")

                quantity = int(quantity_value)

                if quantity <= 0:
                    raise ValueError("Quantity must be greater than zero.")

                product = get_object_or_404(Product, id=product_id)

                if product.stock < quantity:
                    raise ValueError(
                        f"Insufficient stock for {product.name}."
                    )

                price = Decimal(str(product.price))
                gst_rate = Decimal(str(product.gst_rate))

                item_subtotal = price * quantity
                item_gst = item_subtotal * gst_rate / Decimal("100")
                item_total = item_subtotal + item_gst

                subtotal += item_subtotal
                gst_amount += item_gst

                invoice_rows.append({
                    "product": product,
                    "quantity": quantity,
                    "price": price,
                    "gst_rate": gst_rate,
                    "total": item_total
                })

            grand_total = subtotal + gst_amount

            # Save invoice and items together
            with transaction.atomic():

                invoice_number = (
                    "INV-" + timezone.now().strftime("%Y%m%d%H%M%S%f")
                )

                invoice = Invoice.objects.create(
                    invoice_number=invoice_number,
                    customer=customer,
                    distributor=request.user,
                    subtotal=subtotal,
                    gst_amount=gst_amount,
                    grand_total=grand_total
                )

                for row in invoice_rows:

                    InvoiceItem.objects.create(
                        invoice=invoice,
                        product=row["product"],
                        quantity=row["quantity"],
                        price=row["price"],
                        gst_rate=row["gst_rate"],
                        total=row["total"]
                    )

                    # Reduce product stock
                    product = row["product"]
                    product.stock -= row["quantity"]
                    product.save(update_fields=["stock"])

            messages.success(
                request,
                f"Invoice {invoice.invoice_number} created successfully!"
            )

            return redirect("invoice_list")

        except (ValueError, InvalidOperation, TypeError):
            messages.error(
                request,
                "Invalid invoice details. Please check the entered values."
            )
            return redirect("invoice_add")



@login_required
@distributor_required
def invoice_create(request):

    # Fetch products for JavaScript calculations
    products = Product.objects.all()

    product_data = [
        {
            "id": product.id,
            "name": product.name,
            "price": str(product.price),
            "gst": str(product.gst_rate),
        }
        for product in products
    ]

    if request.method == "POST":

        invoice_form = InvoiceForm(request.POST)
        item_formset = InvoiceItemFormSet(
            request.POST,
            prefix="items"
        )

        if invoice_form.is_valid() and item_formset.is_valid():

            try:
                with transaction.atomic():

                    # Create invoice without saving immediately
                    invoice = invoice_form.save(commit=False)

                    # Assign logged-in distributor
                    invoice.distributor = request.user

                    # Generate a unique invoice number
                    last_invoice = (
                        Invoice.objects
                        .order_by("-id")
                        .first()
                    )

                    if last_invoice and last_invoice.invoice_number:
                        try:
                            last_number = int(
                                last_invoice.invoice_number.replace(
                                    "INV-", ""
                                )
                            )
                            next_number = last_number + 1

                        except (ValueError, AttributeError):
                            next_number = Invoice.objects.count() + 1
                    else:
                        next_number = 1

                    invoice.invoice_number = f"INV-{next_number:05d}"

                    # Save invoice
                    invoice.save()

                    # Connect formset to the saved invoice
                    item_formset.instance = invoice

                    # Get invoice items
                    items_to_save = item_formset.save(commit=False)

                    # Delete removed items
                    for deleted_item in item_formset.deleted_objects:
                        deleted_item.delete()

                    subtotal = Decimal("0.00")
                    gst_amount = Decimal("0.00")
                    grand_total = Decimal("0.00")

                    # Save each invoice item
                    for item in items_to_save:

                        if not item.product_id:
                            continue

                        # Get price and GST from selected product
                        price = Decimal(str(item.product.price))
                        gst_rate = Decimal(str(item.product.gst_rate))
                        quantity = int(item.quantity)

                        if quantity <= 0:
                            raise ValueError(
                                "Quantity must be greater than zero."
                            )

                        # Calculate item amounts
                        item_subtotal = price * quantity

                        item_gst = (
                            item_subtotal * gst_rate
                            / Decimal("100")
                        )

                        item_total = item_subtotal + item_gst

                        # Assign correct model fields
                        item.price = price
                        item.gst_rate = gst_rate
                        item.total = item_total

                        item.save()

                        # Add to invoice totals
                        subtotal += item_subtotal
                        gst_amount += item_gst
                        grand_total += item_total

                    # Save final invoice amounts
                    invoice.subtotal = subtotal
                    invoice.gst_amount = gst_amount
                    invoice.grand_total = grand_total

                    invoice.save(
                        update_fields=[
                            "subtotal",
                            "gst_amount",
                            "grand_total",
                        ]
                    )

                messages.success(
                    request,
                    f"Invoice {invoice.invoice_number} created successfully!"
                )

                return redirect("invoice_list")

            except (ValueError, InvalidOperation, TypeError) as error:

                messages.error(
                    request,
                    f"Invoice could not be created: {error}"
                )

        else:
            messages.error(
                request,
                "Please correct the customer and product details."
            )

    else:

        invoice_form = InvoiceForm()
        item_formset = InvoiceItemFormSet(prefix="items")

    context = {
        "invoice_form": invoice_form,
        "item_formset": item_formset,
        "product_data": product_data,
    }

    return render(
        request,
        "invoice_create.html",
        context
    )



@login_required
def invoice_list(request):

    # Get search text from the search box
    search_query = request.GET.get('q', '').strip()

    # Get invoices with related customer and distributor data
    invoices = (
        Invoice.objects
        .select_related('customer', 'distributor')
        .prefetch_related('items__product')
        .annotate(product_count=Count('items', distinct=True))
        .order_by('-invoice_date', '-id')
    )

    # Distributors can only see their own invoices
    if not request.user.is_staff:
        invoices = invoices.filter(distributor=request.user)

    # Search by customer name or invoice number
    if search_query:
        search_filter = (
            Q(customer__name__icontains=search_query) |
            Q(invoice_number__icontains=search_query)
        )

        # Also support searching by numeric database invoice ID
        if search_query.isdigit():
            search_filter |= Q(id=int(search_query))

        invoices = invoices.filter(search_filter)

    # Pagination: 10 invoices per page
    paginator = Paginator(invoices, 10)

    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'invoices': page_obj,
        'page_obj': page_obj,
        'search_query': search_query,
    }

    return render(request, 'invoice_list.html', context)


@login_required
def invoice_pdf(request, invoice_id):

    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'customer',
            'distributor'
        ).prefetch_related(
            'items__product'
        ),
        id=invoice_id
    )

    if not request.user.is_staff:
        if invoice.distributor_id != request.user.id:
            raise PermissionDenied

    # Generate QR code using the helper function
    qr_code_data = build_invoice_qr_data(invoice) # type: ignore

    items = invoice.items.all()

    context = {
        'invoice': invoice,
        'items': items,
        'qr_code_data': qr_code_data,
    }

    html = render(
        request,
        'invoice_pdf.html',
        context
    ).content.decode('utf-8')

    response = HttpResponse(
        content_type='application/pdf'
    )

    response['Content-Disposition'] = (
        f'attachment; filename="{invoice.invoice_number}.pdf"'
    )

    pdf_status = pisa.CreatePDF(
        html,
        dest=response
    )

    if pdf_status.err:
        return HttpResponse(
            "PDF generation failed.",
            status=500
        )

    return response

def pdf_link_callback(uri, rel):

    # Handle uploaded images and files
    if uri.startswith(settings.MEDIA_URL):

        path = os.path.join(
            settings.MEDIA_ROOT,
            uri.replace(settings.MEDIA_URL, "")
        )

    # Handle CSS and static images
    elif uri.startswith(settings.STATIC_URL):

        relative_path = uri.replace(
            settings.STATIC_URL, ""
        )

        path = finders.find(relative_path)

    else:
        return uri

    if not path:
        raise Exception(
            "PDF resource not found: " + uri
        )

    if not os.path.isfile(path):
        raise Exception(
            "File does not exist: " + path
        )

    return path

# 9. Resolve local static and media image paths for xhtml2pdf
def link_callback(uri, rel):

    if uri.startswith(settings.MEDIA_URL):
        path = os.path.join(
            str(settings.MEDIA_ROOT),
            uri[len(settings.MEDIA_URL):]
        )

    elif uri.startswith(settings.STATIC_URL):
        path = finders.find(
            uri[len(settings.STATIC_URL):]
        )

    else:
        return uri

    if not path or not os.path.isfile(path):
        raise Exception(
            f'PDF image file not found: {uri}'
        )

    return path


@login_required
def invoice_list(request):
    if request.user.is_staff:
        invoices = Invoice.objects.select_related(
            "customer", "distributor"
        ).all()

    elif request.user.groups.filter(name="Distributor").exists():
        invoices = Invoice.objects.select_related(
            "customer", "distributor"
        ).filter(distributor=request.user)

    else:
        raise PermissionDenied

    search = request.GET.get("search", "").strip()

    if search:
        invoices = invoices.filter(
            Q(invoice_number__icontains=search) |
            Q(customer__name__icontains=search)
        )

    paginator = Paginator(invoices.order_by("-id"), 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "invoices": page_obj,
        "page_obj": page_obj,
        "search": search,
    }

    return render(request, "invoice_list.html", context)

@login_required
def invoice_qr_preview(request, invoice_id):

    # Find the selected invoice
    invoice = get_object_or_404(
        Invoice,
        id=invoice_id
    )

    # Distributor can only view their own invoice
    if not request.user.is_staff:
        if invoice.distributor != request.user:
            return HttpResponseForbidden(
                "You are not allowed to view this QR code."
            )

    # Prepare product information
    product_summary = []

    for item in invoice.items.select_related('product').all():
        product_summary.append({
            'product_name': item.product.name,
            'quantity': item.quantity,
            'price': str(item.price),
            'gst_rate': str(item.gst_rate),
            'total': str(item.total),
        })

    invoice_data = {
        'invoice_number': invoice.invoice_number,
        'customer_name': invoice.customer.name,
        'invoice_date': (
            invoice.invoice_date.isoformat()
            if invoice.invoice_date else ''
        ),
        'products': product_summary,
        'subtotal': str(invoice.subtotal),
        'gst_amount': str(invoice.gst_amount),
        'grand_total': str(invoice.grand_total),
    }

    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4
    )

    qr.add_data(json.dumps(invoice_data))
    qr.make(fit=True)

    qr_image = qr.make_image(
        fill_color='black',
        back_color='white'
    )

    buffer = BytesIO()
    qr_image.save(buffer, format='PNG')

    qr_base64 = base64.b64encode(
        buffer.getvalue()
    ).decode('utf-8')

    return render(
        request,
        'invoice_qr_preview.html',
        {
            'invoice': invoice,
            'qr_code': qr_base64,
        }
    )

@login_required
def download_invoice_pdf(request, invoice_id):

    # Fetch the selected invoice from the database
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'customer',
            'distributor'
        ).prefetch_related(
            'items__product'
        ),
        id=invoice_id
    )

    # Restrict distributors to their own invoices
    if not request.user.is_staff:
        if invoice.distributor != request.user:
            return HttpResponseForbidden(
                "You are not allowed to download this invoice."
            )

    # Fetch products belonging to this invoice
    invoice_items = invoice.items.select_related(
        'product'
    ).all()

    # Prepare invoice information for the PDF
    context = {
        'invoice': invoice,
        'customer': invoice.customer,
        'distributor': invoice.distributor,
        'invoice_items': invoice_items,
    }

    # Load the existing invoice PDF HTML template
    template = get_template('invoice_pdf.html')
    html = template.render(context)

    # Convert HTML into PDF
    pdf_buffer = BytesIO()

    pdf_status = pisa.CreatePDF(
        html,
        dest=pdf_buffer
    )

    if pdf_status.err:
        return HttpResponse(
            "Unable to generate invoice PDF.",
            status=500
        )

    # Prepare the downloadable PDF response
    response = HttpResponse(
        pdf_buffer.getvalue(),
        content_type='application/pdf'
    )

    response['Content-Disposition'] = (
        f'attachment; filename="Invoice_{invoice.id}.pdf"'
    )

    return response

# Check whether logged-in user is an admin
def is_admin_user(user):
    return user.is_authenticated and user.is_staff


# Admin Registration Frontend Page
@login_required(login_url='admin_login')
@user_passes_test(is_admin_user, login_url='admin_login')
def admin_dashboard(request):

    total_customers = Customer.objects.count()

    total_products = Product.objects.count()

    total_invoices = Invoice.objects.count()

    context = {
        'total_customers': total_customers,
        'total_products': total_products,
        'total_invoices': total_invoices,
    }

    return render(
        request,
        'admin_dashboard.html',
        context
    )


def admin_forgot_password(request):

    if request.method == "POST":

        email = request.POST.get("email", "").strip()

        User = get_user_model()

        admin_user = User.objects.filter(
            email__iexact=email,
            is_staff=True,
            is_active=True
        ).first()

        if admin_user:

            now = timezone.now()

            # Check 60-second OTP request restriction
            previous_otp = PasswordResetOTP.objects.filter(
                user=admin_user,
                is_used=False
            ).order_by("-created_at").first()

            if (
                previous_otp
                and previous_otp.last_sent_at
                and now - previous_otp.last_sent_at < timedelta(seconds=60)
            ):
                messages.error(
                    request,
                    "Please wait 60 seconds before requesting another OTP."
                )
                return redirect("admin_forgot_password")

            # Generate a six-digit OTP
            otp = str(secrets.randbelow(900000) + 100000)

            # Delete previous unused OTP records
            PasswordResetOTP.objects.filter(
                user=admin_user,
                is_used=False
            ).delete()

            # Store hashed OTP in database
            otp_record = PasswordResetOTP.objects.create(
                user=admin_user,
                otp_hash=make_password(otp),
                expires_at=now + timedelta(minutes=10),
                last_sent_at=now
            )

            # Send OTP email
            try:

                subject = (
                    "Advanced Billing System - Password Recovery OTP"
                )

                message = f"""
Hello {admin_user.username},

We received a request to reset your admin password.

Your One-Time Password (OTP) is:

{otp}

This OTP is valid for 10 minutes.

Please do not share this OTP with anyone.

Regards,
Advanced Billing System with QR
"""

                html_message = f"""
                <html>
                <body style="font-family: Arial;
                             background: #f4f6fa;
                             padding: 20px;">

                    <div style="background: white;
                                padding: 25px;
                                border-radius: 10px;
                                max-width: 500px;
                                margin: auto;">

                        <h2 style="color: #1769aa;">
                            Advanced Billing System with QR
                        </h2>

                        <p>Hello {admin_user.username},</p>

                        <p>Your password recovery OTP is:</p>

                        <h1 style="color: #1769aa;
                                   letter-spacing: 8px;">
                            {otp}
                        </h1>

                        <p>This OTP is valid for
                           <b>10 minutes</b>.</p>

                        <p>Do not share this OTP with anyone.</p>

                        <hr>

                        <p>
                            Regards,<br>
                            Advanced Billing System Team
                        </p>

                    </div>
                </body>
                </html>
                """

                sent = send_mail(
                    subject=subject,
                    message=message,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[admin_user.email],
                    html_message=html_message,
                    fail_silently=False
                )

                if sent == 1:

                    request.session["admin_reset_user_id"] = (
                        admin_user.id
                    )

                    messages.success(
                        request,
                        "OTP sent successfully to your registered email."
                    )

                    return redirect("admin_verify_otp")

                raise Exception("Email could not be sent.")

            except Exception as e:

                otp_record.delete()

                print("OTP Email Error:", str(e))

                messages.error(
                    request,
                    "Unable to send OTP. Check your email configuration."
                )

        else:

            messages.error(
                request,
                "If the email belongs to an admin account, "
                "an OTP will be sent."
            )

    return render(request, "forgot_password.html")


def admin_verify_otp(request):

    user_id = request.session.get("admin_reset_user_id")

    if not user_id:
        messages.error(request, "Please request a new OTP.")
        return redirect("admin_forgot_password")

    User = get_user_model()

    admin_user = User.objects.filter(
        id=user_id,
        is_staff=True,
        is_active=True
    ).first()

    if not admin_user:
        request.session.pop("admin_reset_user_id", None)
        return redirect("admin_forgot_password")

    otp_record = PasswordResetOTP.objects.filter(
        user=admin_user,
        is_used=False
    ).order_by("-created_at").first()

    if not otp_record:
        messages.error(request, "OTP not found. Request a new OTP.")
        return redirect("admin_forgot_password")

    if request.method == "POST":

        entered_otp = request.POST.get("otp", "").strip()

        if timezone.now() > otp_record.expires_at:
            messages.error(request, "OTP has expired. Request a new OTP.")
            return redirect("admin_forgot_password")

        if otp_record.attempts >= 5:
            otp_record.is_used = True
            otp_record.save()

            messages.error(
                request,
                "Maximum OTP attempts exceeded. Request a new OTP."
            )
            return redirect("admin_forgot_password")

        otp_record.attempts += 1
        otp_record.save()

        if check_password(entered_otp, otp_record.otp_hash):

            otp_record.is_verified = True
            otp_record.save()

            request.session["admin_otp_verified"] = True

            messages.success(
                request,
                "OTP verified successfully. Create your new password."
            )

            return redirect("admin_reset_password")

        messages.error(request, "Invalid OTP. Please try again.")

    return render(request, "verify_otp.html")

def admin_reset_password(request):

    user_id = request.session.get("admin_reset_user_id")

    if not user_id or not request.session.get("admin_otp_verified"):
        messages.error(request, "Please verify your OTP first.")
        return redirect("admin_forgot_password")

    User = get_user_model()

    admin_user = User.objects.filter(
        id=user_id,
        is_staff=True,
        is_active=True
    ).first()

    if not admin_user:
        request.session.flush()
        return redirect("admin_forgot_password")

    otp_record = PasswordResetOTP.objects.filter(
        user=admin_user,
        is_used=False,
        is_verified=True
    ).order_by("-created_at").first()

    if not otp_record or timezone.now() > otp_record.expires_at:
        messages.error(
            request,
            "Your OTP verification has expired. Please start again."
        )
        request.session.flush()
        return redirect("admin_forgot_password")

    if request.method == "POST":

        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")

        if len(password) < 8:
            messages.error(
                request,
                "Password must contain at least 8 characters."
            )

        elif password != confirm_password:
            messages.error(
                request,
                "Passwords do not match."
            )

        else:

            admin_user.set_password(password)
            admin_user.save()

            otp_record.is_used = True
            otp_record.save()

            request.session.flush()

            messages.success(
                request,
                "Admin password changed successfully. Please log in."
            )

            return redirect("admin_login")

    return render(request, "reset_password.html")


class DistributorCustomerRegistrationAPI(generics.ListCreateAPIView):

    serializer_class = CustomerRegistrationSerializer

    authentication_classes = [SessionAuthentication]

    permission_classes = [
        IsAuthenticated,
        IsDistributor,
    ]

    def get_queryset(self):
        return Customer.objects.filter(
            distributor=self.request.user
        ).order_by('-id')

    def perform_create(self, serializer):
        serializer.save(
            distributor=self.request.user
        )

@login_required
def distributor_customer_register_page(request):

    # Check whether the logged-in user belongs to Distributor group
    if not request.user.groups.filter(name="Distributor").exists():
        return HttpResponseForbidden(
            "Only distributors can access this page."
        )

    return render(
        request,
        "distributor_customer_register.html"
    )



@login_required
@admin_required
def admin_reports(request):
    invoices = Invoice.objects.all().order_by('-invoice_date')

    start_date = request.GET.get('start_date', '').strip()
    end_date = request.GET.get('end_date', '').strip()

    errors = []
    filtered_invoices = Invoice.objects.none()

    # Run validation only after the user submits the form.
    if request.GET.get('generate') == '1':

        # Validate empty dates
        if not start_date:
            errors.append("Please select a start date.")

        if not end_date:
            errors.append("Please select an end date.")

        # Validate date format
        start = None
        end = None

        if start_date:
            try:
                start = datetime.strptime(
                    start_date, '%Y-%m-%d'
                ).date()
            except ValueError:
                errors.append("Please enter a valid start date.")

        if end_date:
            try:
                end = datetime.strptime(
                    end_date, '%Y-%m-%d'
                ).date()
            except ValueError:
                errors.append("Please enter a valid end date.")

        # Validate date range
        if start and end and start > end:
            errors.append(
                "Start date cannot be later than end date."
            )

        # Filter invoices only when validation succeeds.
        # __date__range includes invoices created on the end date itself.
        if not errors:
            filtered_invoices = invoices.filter(
                invoice_date__date__range=(start, end)
            ).order_by('-invoice_date')

    report_generated = request.GET.get('generate') == '1' and not errors

    # Show every invoice until a valid date range is chosen.
    invoice_report = (
        filtered_invoices if report_generated else invoices
    ).select_related('customer')

    sales = invoice_report.aggregate(
        total=Sum('grand_total'),
        average=Avg('grand_total'),
    )
    products = Product.objects.order_by('name')

    context = {
        'invoices': filtered_invoices,
        'invoice_report': invoice_report,
        'product_report': products,
        'customer_report': Customer.objects.order_by('name'),
        'report_generated': report_generated,
        'start_date': start_date,
        'end_date': end_date,
        'errors': errors,
        'total_invoices': invoice_report.count(),
        'total_sales': sales['total'] or Decimal('0.00'),
        'average_invoice': sales['average'] or Decimal('0.00'),
        'total_customers': Customer.objects.count(),
        'total_products': products.count(),
        'total_stock': products.aggregate(total=Sum('stock'))['total'] or 0,
    }

    return render(request, 'reports.html', context)


def admin_reports_pdf(request):

    # Check admin permission
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponseForbidden(
            "You are not authorized to download this report."
        )

    # Get date filter form
    report_form = InvoiceReportFilterForm(request.GET or None)

    # Start with all invoices
    invoices = Invoice.objects.select_related(
        "customer"
    ).all()

    # Validate and apply selected dates
    if not report_form.is_valid():
        return HttpResponse(
            "Invalid date range. Please check your selected dates.",
            status=400
        )

    start_date = report_form.cleaned_data.get("start_date")
    end_date = report_form.cleaned_data.get("end_date")

    if start_date:
        invoices = invoices.filter(
            invoice_date__date__gte=start_date
        )

    if end_date:
        invoices = invoices.filter(
            invoice_date__date__lte=end_date
        )

    invoices = invoices.order_by("-invoice_date")

    # Calculate invoice summary
    summary = invoices.aggregate(
        total_invoices=Count("id"),
        total_amount=Sum("grand_total")
    )

    total_invoices = summary["total_invoices"] or 0
    total_amount = summary["total_amount"] or 0

    # PDF template data
    context = {
        "invoice_report": invoices,
        "total_invoices": total_invoices,
        "total_amount": total_amount,
        "start_date": start_date,
        "end_date": end_date,
    }

    # Generate HTML from PDF template
    html = render_to_string(
        "reports_pdf.html",
        context
    )

    # Create PDF in memory
    pdf_file = BytesIO()

    pdf_status = pisa.CreatePDF(
        html,
        dest=pdf_file,
        encoding="UTF-8"
    )

    # Check PDF generation
    if pdf_status.err:
        return HttpResponse(
            "Error occurred while generating PDF.",
            status=500
        )

    # Return downloadable PDF
    response = HttpResponse(
        pdf_file.getvalue(),
        content_type="application/pdf"
    )

    response["Content-Disposition"] = (
        'attachment; filename="invoice_report.pdf"'
    )

    return response



@login_required
def qr_code_decoder(request):

    if request.method != 'POST':
        return JsonResponse({
            'success': False,
            'message': 'Only POST requests are allowed.'
        }, status=405)

    # Get uploaded QR image
    uploaded_file = request.FILES.get('image')

    if not uploaded_file:
        return JsonResponse({
            'success': False,
            'message': 'Please upload a QR code image.'
        }, status=400)

    # Validate image size
    if uploaded_file.size > 5 * 1024 * 1024:
        return JsonResponse({
            'success': False,
            'message': 'Image size must not exceed 5 MB.'
        }, status=400)

    # Validate file extension
    allowed_extensions = ['.png', '.jpg', '.jpeg']

    file_name = uploaded_file.name.lower()

    if not any(file_name.endswith(ext) for ext in allowed_extensions):
        return JsonResponse({
            'success': False,
            'message': 'Only PNG and JPG images are allowed.'
        }, status=400)

    try:
        # Read uploaded image
        image_bytes = uploaded_file.read()

        # Decode QR using OpenCV utility
        decoded_data = decode_qr_image(image_bytes)

        if not decoded_data:
            return JsonResponse({
                'success': False,
                'message': 'No QR code found in the image.'
            }, status=400)

        # Return decoded QR data
        return JsonResponse({
            'success': True,
            'message': 'QR code read successfully.',
            'decoded_data': decoded_data
        }, status=200)

    except ValueError as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        }, status=400)

    except Exception:
        return JsonResponse({
            'success': False,
            'message': 'An unexpected error occurred while reading QR code.'
        }, status=500)


def decode_qr_invoice(request):

    invoice_data = None

    if request.method == "POST":

        # Get uploaded image
        image_file = request.FILES.get("qr_image")

        if not image_file:
            messages.error(
                request,
                "Please select a QR code image before submitting."
            )

        elif image_file.size == 0:
            messages.error(
                request,
                "The uploaded file is empty."
            )

        elif image_file.size > 5 * 1024 * 1024:
            messages.error(
                request,
                "File size must not exceed 5 MB."
            )

        else:
            try:
                # Read uploaded image
                image_bytes = image_file.read()

                if not image_bytes:
                    raise ValueError("The uploaded image is empty.")

                # Convert image bytes into OpenCV image
                image_array = np.frombuffer(
                    image_bytes,
                    dtype=np.uint8
                )

                image = cv2.imdecode(
                    image_array,
                    cv2.IMREAD_COLOR
                )

                if image is None:
                    raise ValueError(
                        "Invalid image. Please upload PNG or JPG."
                    )

                # Improve QR detection using grayscale and resizing
                gray = cv2.cvtColor(
                    image,
                    cv2.COLOR_BGR2GRAY
                )

                gray = cv2.resize(
                    gray,
                    None,
                    fx=2,
                    fy=2,
                    interpolation=cv2.INTER_CUBIC
                )

                detector = cv2.QRCodeDetector()

                # First try resized grayscale image
                qr_data, points, _ = detector.detectAndDecode(gray)

                # Try original image if first attempt fails
                if not qr_data or not qr_data.strip():
                    qr_data, points, _ = detector.detectAndDecode(image)

                if not qr_data or not qr_data.strip():
                    raise ValueError(
                        "No QR code found. Please upload a clear, valid QR code image."
                    )

                # Convert decoded QR text into JSON
                data = json.loads(qr_data)

                if not isinstance(data, dict):
                    raise ValueError("Invalid invoice QR code data.")

                # Validate required invoice fields
                required_fields = [
                    "invoice_number",
                    "customer_name",
                    "total_amount"
                ]

                missing_fields = [
                    field for field in required_fields
                    if field not in data
                    or data[field] is None
                    or (
                        isinstance(data[field], str)
                        and not data[field].strip()
                    )
                ]

                if missing_fields:
                    raise ValueError(
                        "Missing invoice fields: "
                        + ", ".join(missing_fields)
                    )

                # Validate invoice items
                items = data.get("items", [])

                if not isinstance(items, list):
                    raise ValueError("Invalid product details.")

                # Validate total amount
                total_amount = float(data["total_amount"])

                if not np.isfinite(total_amount) or total_amount < 0:
                    raise ValueError("Invalid invoice total.")

                # Validate each product
                for item in items:

                    if not isinstance(item, dict):
                        raise ValueError(
                            "Invalid product information."
                        )

                    product_name = item.get("product_name")

                    quantity = int(item.get("quantity", 0))

                    price = float(item.get("price", 0))

                    if (
                        not isinstance(product_name, str)
                        or not product_name.strip()
                    ):
                        raise ValueError("Invalid product name.")

                    if (
                        quantity <= 0
                        or not np.isfinite(price)
                        or price < 0
                    ):
                        raise ValueError(
                            "Invalid quantity or price."
                        )

                    # Calculate subtotal
                    item["quantity"] = quantity
                    item["price"] = price
                    item["subtotal"] = quantity * price

                # Prepare invoice information for template
                invoice_data = {
                    "invoice_number": data["invoice_number"],
                    "customer_name": data["customer_name"],
                    "product_count": data.get(
                        "product_count",
                        len(items)
                    ),
                    "total_amount": total_amount,
                    "items": items
                }

                # Success message
                messages.success(
                    request,
                    "QR Code decoded successfully! Invoice details loaded."
                )

            except json.JSONDecodeError:
                messages.error(
                    request,
                    "Invalid QR data. The QR code does not contain valid JSON."
                )

            except (ValueError, TypeError, OverflowError) as e:
                messages.error(request, str(e))

            except Exception as e:
                messages.error(
                    request,
                    f"Unable to process the QR image: {str(e)}"
                )

    return render(
        request,
        "qr_invoice_details.html",
        {
            "invoice_data": invoice_data
        }
    )

@login_required
def generate_invoice_qr(request, invoice_id):

    # Fetch saved invoice from database
    invoice = get_object_or_404(
        Invoice.objects.select_related('customer'),
        id=invoice_id
    )

    # Fetch invoice details
    invoice_data = {
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "customer_name": invoice.customer.name,
        "total_amount": str(invoice.grand_total),
        "invoice_date": invoice.invoice_date.strftime("%d-%m-%Y"),
    }

    # Convert invoice data into JSON
    qr_data = json.dumps(invoice_data, indent=4)

    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )

    qr.add_data(qr_data)
    qr.make(fit=True)

    # Create QR image
    qr_image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    # Save image in memory
    buffer = BytesIO()
    qr_image.save(buffer, format="PNG")
    buffer.seek(0)

    # Return QR image
    response = HttpResponse(
        buffer.getvalue(),
        content_type="image/png"
    )

    response['Content-Disposition'] = (
        f'inline; filename="invoice_{invoice.id}_qr.png"'
    )

    return response


@login_required
def invoice_preview(request, invoice_id):

    # Get invoice from database
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'customer',
            'distributor'
        ).prefetch_related(
            'items__product'
        ),
        id=invoice_id
    )

    # Allow admin and invoice owner only
    if not request.user.is_staff:
        if invoice.distributor_id != request.user.id:
            raise PermissionDenied

    # Get invoice items
    invoice_items = invoice.items.all()

    # Get invoice date safely
    invoice_date = None

    for field_name in [
        'invoice_date',
        'date',
        'created_on',
        'created',
        'timestamp'
    ]:
        if hasattr(invoice, field_name):
            invoice_date = getattr(invoice, field_name)

            if invoice_date:
                break

    # Convert invoice date to text
    if invoice_date:
        invoice_date_text = str(invoice_date)
    else:
        invoice_date_text = "Date not available"

    # Prepare QR code information
    qr_data = {
        "invoice_number": invoice.invoice_number,
        "customer_name": invoice.customer.name,
        "product_count": invoice_items.count(),
        "total_amount": str(invoice.grand_total),
        "date": invoice_date_text
    }

    # Convert invoice information into JSON
    qr_text = json.dumps(qr_data)

    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        box_size=10,
        border=4
    )

    qr.add_data(qr_text)
    qr.make(fit=True)

    qr_image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    # Convert QR image into Base64
    buffer = BytesIO()
    qr_image.save(buffer, format="PNG")

    qr_base64 = base64.b64encode(
        buffer.getvalue()
    ).decode()

    # Prepare context
    context = {
        'invoice': invoice,
        'invoice_items': invoice_items,
        'qr_code': qr_base64,
        'invoice_date': invoice_date,
        'invoice_date_text': invoice_date_text,
    }

    return render(
        request,
        'invoice_preview.html',
        context
    )

@login_required
def invoice_details(request, invoice_id):

    # Fetch invoice and its related customer from database
    invoice = get_object_or_404(
        Invoice.objects.select_related('customer', 'distributor'),
        id=invoice_id
    )

    # Allow staff to view all invoices.
    # Distributors can view only their own invoices.
    if not request.user.is_staff:
        if invoice.distributor_id != request.user.id:
            raise PermissionDenied

    # Find the actual date field defined in the Invoice model
    invoice_date = None

    for field in Invoice._meta.get_fields():
        if isinstance(field, (DateField, DateTimeField)):
            if field.name in ('id',):
                continue

            value = getattr(invoice, field.name, None)

            if value is not None:
                invoice_date = value
                break

    context = {
        'invoice_id': invoice.id,
        'customer_name': invoice.customer.name,
        'total_amount': invoice.grand_total,
        'invoice_date': invoice_date,
    }

    return render(
        request,
        'invoice_details.html',
        context
    )

# ---------------- LOGOUT ----------------


@login_required
@require_POST
def logout_view(request):

    auth_logout(request)

    messages.success(request, "You have been logged out successfully.")

    return redirect('home')


@login_required
def user_logout(request):

    logout(request)

    messages.success(
        request,
        'You have been logged out successfully.'
    )

    return redirect('home')
