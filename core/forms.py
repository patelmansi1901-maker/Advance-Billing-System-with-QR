from decimal import Decimal
import re

from django import forms
from django.core.exceptions import ValidationError

from .models import Product, Category, Customer



from django import forms
from django.contrib.auth import get_user_model
from .models import Product


class CustomerForm(forms.ModelForm):
    """Validate customer details and expose distributor assignment to admins."""

    class Meta:
        model = Customer
        fields = [
            "name", "email", "phone", "address", "city", "state",
            "postal_code", "gst_number", "distributor",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "inputmode": "numeric", "maxlength": "10"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "city": forms.TextInput(attrs={"class": "form-control", "autocomplete": "address-level2"}),
            "state": forms.TextInput(attrs={"class": "form-control", "autocomplete": "address-level1"}),
            "postal_code": forms.TextInput(attrs={"class": "form-control", "inputmode": "numeric", "maxlength": "6"}),
            "gst_number": forms.TextInput(attrs={"class": "form-control", "maxlength": "15"}),
            "distributor": forms.Select(attrs={"class": "form-control"}),
        }
        labels = {"name": "Customer name", "postal_code": "PIN code", "gst_number": "GST number (optional)"}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["gst_number"].required = False
        self.fields["distributor"].required = False
        self.fields["distributor"].empty_label = "Unassigned customer"
        self.fields["distributor"].queryset = get_user_model().objects.none()

        if user and (user.is_staff or user.is_superuser):
            self.fields["distributor"].queryset = get_user_model().objects.filter(
                groups__name="Distributor", is_active=True, is_staff=False
            ).distinct().order_by("username")
        else:
            self.fields.pop("distributor")

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if len(name) < 2:
            raise ValidationError("Enter a customer name with at least 2 characters.")
        return name

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_address(self):
        address = self.cleaned_data["address"].strip()
        if len(address) > 500:
            raise ValidationError("Address cannot exceed 500 characters.")
        return address

    def clean_city(self):
        city = self.cleaned_data["city"].strip()
        if not city:
            raise ValidationError("City is required.")
        return city

    def clean_state(self):
        state = self.cleaned_data["state"].strip()
        if not state:
            raise ValidationError("State is required.")
        return state

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if not re.fullmatch(r"[0-9]{10}", phone):
            raise ValidationError("Phone number must contain exactly 10 digits.")
        return phone

    def clean_postal_code(self):
        postal_code = self.cleaned_data["postal_code"].strip()
        if not re.fullmatch(r"[1-9][0-9]{5}", postal_code):
            raise ValidationError("Enter a valid 6-digit PIN code.")
        return postal_code

    def clean_gst_number(self):
        gst_number = (self.cleaned_data.get("gst_number") or "").strip().upper()
        if gst_number and not re.fullmatch(
            r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]", gst_number
        ):
            raise ValidationError("Enter a valid 15-character GST number.")
        return gst_number or None


class ProductForm(forms.ModelForm):

    class Meta:
        model = Product

        fields = [
            'name',
            'product_code',
            'category',
            'description',
            'price',
            'stock',
            'gst_rate',
            'unit',
            'barcode',
            'is_active',
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter product name'
            }),

            'product_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter product code'
            }),

            'category': forms.Select(attrs={
                'class': 'form-control'
            }),

            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3
            }),

            'price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0.01',
                'step': '0.01'
            }),

            'stock': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0'
            }),

            'gst_rate': forms.Select(attrs={
                'class': 'form-control'
            }),

            'unit': forms.Select(attrs={
                'class': 'form-control'
            }),

            'barcode': forms.TextInput(attrs={
                'class': 'form-control'
            }),
        }

    def clean_name(self):
        name = self.cleaned_data.get('name')

        if not name or not name.strip():
            raise forms.ValidationError(
                "Product name is required."
            )

        return name.strip()

    def clean_price(self):
        price = self.cleaned_data.get('price')

        if price is None or price <= 0:
            raise forms.ValidationError(
                "Product price must be greater than zero."
            )

        return price

    def clean_stock(self):
        stock = self.cleaned_data.get('stock')

        if stock is None or stock < 0:
            raise forms.ValidationError(
                "Stock quantity cannot be negative."
            )

        return stock

    def clean_gst_rate(self):
            gst = self.cleaned_data.get("gst_rate")

            if not gst:
                return gst

            try:
                gst_value = Decimal(str(gst))
            except (TypeError, ValueError):
                raise forms.ValidationError(
                    "Please enter a valid GST rate."
             )

            if gst_value < 0 or gst_value > 100:
                raise forms.ValidationError(
                    "GST rate must be between 0 and 100."
                )

        # Keep the original string because GST uses model choices.
            return str(gst)
    
    def clean_product_code(self):
        code = self.cleaned_data.get('product_code')

        if code:
            code = code.strip()

            existing = Product.objects.filter(
                product_code__iexact=code
            )

            if self.instance.pk:
                existing = existing.exclude(
                    pk=self.instance.pk
                )

            if existing.exists():
                raise forms.ValidationError(
                    "This product code already exists."
                )

        return code

    def clean_barcode(self):
        barcode = self.cleaned_data.get('barcode')

        if barcode:
            barcode = barcode.strip()

            existing = Product.objects.filter(
                barcode=barcode
            )

            if self.instance.pk:
                existing = existing.exclude(
                    pk=self.instance.pk
                )

            if existing.exists():
                raise forms.ValidationError(
                    "This barcode already exists."
                )

        return barcode

from django import forms
from .models import Product


class ProductUpdateForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name",
            "product_code",
            "category",
            "price",
            "gst_rate",
            "stock",
            "unit",
            "is_active",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter product name",
            }),
            "product_code": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter product code",
            }),
            "category": forms.Select(attrs={
                "class": "form-control",
            }),
            "price": forms.NumberInput(attrs={
                "class": "form-control",
                "step": "0.01",
                "min": "0",
            }),
            "gst_rate": forms.Select(attrs={
                "class": "form-control",
            }),
            "stock": forms.NumberInput(attrs={
                "class": "form-control",
                "min": "0",
            }),
            "unit": forms.Select(attrs={
                "class": "form-control",
            }),
            "is_active": forms.CheckboxInput(attrs={
                "class": "form-check-input",
            }),
        }

    def clean_price(self):
        price = self.cleaned_data["price"]

        if price < 0:
            raise forms.ValidationError(
                "Price cannot be negative."
            )

        return price

    def clean_stock(self):
        stock = self.cleaned_data["stock"]

        if stock < 0:
            raise forms.ValidationError(
                "Stock cannot be negative."
            )

        return stock

from django import forms
from django.forms import inlineformset_factory

from .models import Invoice, InvoiceItem, Customer, Product


class InvoiceForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ["customer"]

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)

        if user and user.is_staff:
            self.fields["customer"].queryset = Customer.objects.all()

        elif user and user.is_authenticated:
            self.fields["customer"].queryset = Customer.objects.filter(
                distributor=user
            )

        else:
            self.fields["customer"].queryset = Customer.objects.none()


class InvoiceItemForm(forms.ModelForm):
    class Meta:
        model = InvoiceItem
        fields = ["product", "quantity"]

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)

        if user and user.is_staff:
            self.fields["product"].queryset = Product.objects.all()

        elif user and user.is_authenticated:
            self.fields["product"].queryset = Product.objects.filter(
                distributor=user
            )

        else:
            self.fields["product"].queryset = Product.objects.none()


InvoiceItemFormSet = inlineformset_factory(
    Invoice,
    InvoiceItem,
    form=InvoiceItemForm,
    extra=1,
    can_delete=True
)

from django import forms
from django.core.exceptions import ValidationError


class InvoiceReportFilterForm(forms.Form):
    start_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            "type": "date",
            "class": "form-control",
        }),
        label="Start Date"
    )

    end_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            "type": "date",
            "class": "form-control",
        }),
        label="End Date"
    )

    def clean(self):
        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")

        if start_date and end_date and start_date > end_date:
            raise ValidationError(
                "Start date cannot be later than end date."
            )

        return cleaned_data
