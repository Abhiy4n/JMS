from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from .models import (
    BUSINESS_SOURCE_TERM_PRESETS,
    BusinessSource,
    BusinessSourceTermEditLog,
    Customer,
    LoginEvent,
    Role,
    User,
    UserSession,
)


ALLOWED_EMAIL_SUFFIXES = {
    "com",
    "org",
    "net",
    "edu",
    "gov",
    "mil",
    "int",
    "np",
    "co",
    "io",
    "me",
    "info",
}


def validate_customer_phone(value):
    if value and (not value.isascii() or not value.isdigit() or len(value) not in (9, 10)):
        raise serializers.ValidationError("Enter a phone number with 9 or 10 digits.")
    return value


def validate_customer_email(value):
    email = value.strip()
    if not email:
        return email

    try:
        validate_email(email)
    except DjangoValidationError as error:
        raise serializers.ValidationError("Enter a valid email address.") from error

    domain = email.rsplit("@", 1)[-1].lower()
    suffix = domain.rsplit(".", 1)[-1]
    if suffix not in ALLOWED_EMAIL_SUFFIXES:
        raise serializers.ValidationError(
            "Use an email address with a recognized domain such as .com or .np."
        )
    return email


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "name", "email", "company_name", "profile_picture", "role", "is_staff")
        read_only_fields = fields


class CompanyNameSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(max_length=255, trim_whitespace=True)

    class Meta:
        model = User
        fields = ("company_name",)

    def validate_company_name(self, value):
        if not value:
            raise serializers.ValidationError("Company name is required.")
        return value


PROFILE_PICTURE_MAX_BYTES = 5 * 1024 * 1024
PROFILE_PICTURE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


class ProfilePictureSerializer(serializers.Serializer):
    profile_picture = serializers.ImageField()

    def validate_profile_picture(self, value):
        if value.size > PROFILE_PICTURE_MAX_BYTES:
            raise serializers.ValidationError("Profile picture must be 5 MB or smaller.")
        # content_type is detected from the decoded image, not the client's filename.
        if getattr(value, "content_type", None) not in PROFILE_PICTURE_EXTENSIONS:
            raise serializers.ValidationError("Use a JPG, PNG, WebP, or GIF image.")
        return value


class RegisterSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_email(self, value):
        email = value.lower().strip()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return email

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        return User.objects.create_user(
            email=validated_data["email"],
            name=validated_data["name"].strip(),
            password=validated_data["password"],
            role=Role.ADMIN,
        )


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate(self, attrs):
        email = attrs["email"].lower().strip()
        password = attrs["password"]
        user = authenticate(
            request=self.context.get("request"),
            email=email,
            password=password,
        )
        if user is None:
            raise serializers.ValidationError("Invalid email or password.")
        if not user.is_active:
            raise serializers.ValidationError("This account is inactive.")
        attrs["user"] = user
        return attrs


class UserSessionSerializer(serializers.ModelSerializer):
    current = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()

    class Meta:
        model = UserSession
        fields = (
            "id",
            "device_name",
            "device_type",
            "browser",
            "operating_system",
            "ip_address",
            "location",
            "created_at",
            "last_seen_at",
            "expires_at",
            "revoked_at",
            "status",
            "current",
        )
        read_only_fields = fields

    def get_current(self, obj):
        current_session = self.context.get("current_session")
        return current_session is not None and obj.pk == current_session.pk

    def get_status(self, obj):
        if obj.revoked_at is not None:
            return "revoked"
        if obj.expires_at <= timezone.now():
            return "expired"
        return "active"

    def get_location(self, obj):
        from .request_metadata import resolve_location
        return resolve_location(obj.ip_address, obj.location)


class LoginEventSerializer(serializers.ModelSerializer):
    location = serializers.SerializerMethodField()

    class Meta:
        model = LoginEvent
        fields = (
            "id",
            "session_id",
            "is_new_device",
            "device_name",
            "device_type",
            "browser",
            "operating_system",
            "ip_address",
            "location",
            "occurred_at",
        )
        read_only_fields = fields

    def get_location(self, obj):
        from .request_metadata import resolve_location
        return resolve_location(obj.ip_address, obj.location)


class NewBusinessSourceCategorySerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    channel_type = serializers.ChoiceField(choices=BusinessSource.ChannelType.choices)
    description = serializers.CharField(required=False, allow_blank=True)
    source_type = serializers.ChoiceField(choices=BusinessSource.Type.choices, required=False)
    market_segment = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    phone = serializers.CharField(max_length=10, required=False, allow_blank=True)
    pan_vat_number = serializers.CharField(max_length=32, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    address = serializers.CharField(required=False, allow_blank=True)
    monthly_interest_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)
    interest_credit_basis = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)
    upfront_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0.00"),
        max_value=Decimal("100.00"), required=False, allow_null=True,
    )
    upfront_days = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    daily_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0.00"),
        max_value=Decimal("100.00"), required=False, allow_null=True,
    )
    daily_divisor = serializers.IntegerField(min_value=1, required=False, allow_null=True)

    def validate(self, attrs):
        # Legacy inline creation follows exactly the same identity rules.
        source = BusinessSourceSerializer(
            data=attrs,
            context={**self.context, "legacy_customer_source": True},
        )
        source.is_valid(raise_exception=True)
        return source.validated_data


class CustomerSerializer(serializers.ModelSerializer):
    customer_type = serializers.ChoiceField(choices=Customer.Type.choices, required=False)
    monthly_interest_amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.00"), required=False, allow_null=True,
    )
    interest_credit_basis = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True,
    )
    phone = serializers.CharField(
        required=False, allow_blank=True, max_length=10, trim_whitespace=False
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    source_name = serializers.CharField(source="business_source.name", read_only=True)
    business_source = serializers.PrimaryKeyRelatedField(
        queryset=BusinessSource.objects.all(),
        required=False,
        allow_null=True,
    )
    new_business_source = NewBusinessSourceCategorySerializer(write_only=True, required=False)
    credit_interest_type = serializers.SerializerMethodField()
    credit_interest_amount = serializers.SerializerMethodField()
    credit_basis = serializers.SerializerMethodField()
    credit_period_days = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = (
            "id",
            "name",
            "phone",
            "email",
            "customer_type",
            "is_active",
            "monthly_interest_amount",
            "interest_credit_basis",
            "business_source",
            "source_entry",
            "new_business_source",
            "source_name",
            "credit_interest_type",
            "credit_interest_amount",
            "credit_basis",
            "credit_period_days",
            "created_at",
        )
        read_only_fields = ("id", "source_name", "source_entry", "created_at")

    def validate_phone(self, value):
        return validate_customer_phone(value)

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            fields["business_source"].queryset = BusinessSource.objects.filter(
                created_by=request.user,
            )
        return fields

    def validate_email(self, value):
        return validate_customer_email(value)

    def get_credit_interest_type(self, obj):
        return obj.credit_terms()[0]

    def get_credit_interest_amount(self, obj):
        value = obj.credit_terms()[1]
        return f"{value:.2f}" if value is not None else None

    def get_credit_basis(self, obj):
        value = obj.credit_terms()[2]
        return f"{value:.2f}" if value is not None else None

    def get_credit_period_days(self, obj):
        return obj.credit_terms()[3]

    def validate(self, attrs):
        # A linked source supplies authoritative terms, preventing rate overrides
        # in the customer payload. Existing bill snapshots remain unchanged.
        if self.instance and self.instance.source_entry_id:
            shared = {"name", "phone", "email", "business_source", "new_business_source", "customer_type", "monthly_interest_amount", "interest_credit_basis"}
            if shared.intersection(attrs):
                raise serializers.ValidationError({"detail": "Edit shared customer details through the linked Business Source."})
            # Status remains independent of the source and needs no credit-term validation.
            return attrs
        source = attrs.get("business_source", self.instance.business_source if self.instance else None)
        if source:
            attrs["customer_type"] = source.source_type
            attrs["monthly_interest_amount"], attrs["interest_credit_basis"] = (
                (source.monthly_interest_amount, source.interest_credit_basis)
                if source.source_type == BusinessSource.Type.DYNAMIC else (None, None)
            )
        kind = attrs.get("customer_type", self.instance.customer_type if self.instance else Customer.Type.INDIVIDUAL)
        if kind == Customer.Type.DYNAMIC:
            for field in ("monthly_interest_amount", "interest_credit_basis"):
                value = attrs.get(field, getattr(self.instance, field, None))
                if value is None:
                    raise serializers.ValidationError({field: "Required for a Dynamic Customer."})
        else:
            attrs["monthly_interest_amount"] = None
            attrs["interest_credit_basis"] = None
        has_existing_source = "business_source" in attrs
        has_new_source = "new_business_source" in attrs
        if has_existing_source and has_new_source:
            raise serializers.ValidationError(
                "Provide only one legacy business source."
            )
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["customer_type"] = instance.effective_customer_type
        if instance.business_source_id:
            source = instance.business_source
            data["monthly_interest_amount"] = f"{source.monthly_interest_amount:.2f}" if source.monthly_interest_amount is not None else None
            data["interest_credit_basis"] = f"{source.interest_credit_basis:.2f}" if source.interest_credit_basis is not None else None
        return data

    @transaction.atomic
    def create(self, validated_data):
        new_source_data = validated_data.pop("new_business_source", None)
        if new_source_data is not None:
            request = self.context["request"]
            source = BusinessSource.objects.create(
                created_by=request.user,
                **new_source_data,
            )
            from .source_customers import sync_source_customer
            sync_source_customer(source)
            validated_data["business_source"] = source
        return Customer.objects.create(**validated_data)


class InitialCustomerSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    phone = serializers.CharField(
        max_length=10, required=False, allow_blank=True, trim_whitespace=False
    )
    email = serializers.EmailField(required=False, allow_blank=True)

    def validate_phone(self, value):
        return validate_customer_phone(value)

    def validate_email(self, value):
        return validate_customer_email(value)


class BusinessSourceTermEditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessSourceTermEditLog
        fields = ("id", "edit_id", "field", "old_value", "new_value", "changed_by", "changed_at", "reason")
        read_only_fields = fields


class BusinessSourceSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=255)
    customer_count = serializers.SerializerMethodField()
    has_pledges = serializers.SerializerMethodField()
    term_edit_log = BusinessSourceTermEditLogSerializer(source="term_edit_logs", many=True, read_only=True)
    first_customer = InitialCustomerSerializer(write_only=True, required=False)
    reason = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500)
    upfront_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0.00"),
        max_value=Decimal("100.00"), required=False, allow_null=True,
    )
    upfront_days = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    daily_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0.00"),
        max_value=Decimal("100.00"), required=False, allow_null=True,
    )
    daily_divisor = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    monthly_interest_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.00"), required=False, allow_null=True)
    interest_credit_basis = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True)
    interest_type = serializers.ChoiceField(choices=BusinessSource.InterestType.choices, required=False, allow_null=True)
    interest_percentage = serializers.DecimalField(max_digits=9, decimal_places=4, min_value=Decimal("0.0001"), required=False, allow_null=True)
    interest_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True)
    days = serializers.IntegerField(min_value=1, required=False, allow_null=True)

    class Meta:
        model = BusinessSource
        fields = (
            "id",
            "name",
            "source_type",
            "phone",
            "pan_vat_number",
            "market_segment",
            "email",
            "address",
            "interest_type",
            "interest_percentage",
            "interest_amount",
            "days",
            "upfront_percent",
            "upfront_days",
            "daily_percent",
            "daily_divisor",
            "monthly_interest_amount",
            "interest_credit_basis",
            "channel_type",
            "status",
            "description",
            "customer_count",
            "has_pledges",
            "term_edit_log",
            "first_customer",
            "reason",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "customer_count", "has_pledges", "created_at", "updated_at")

    def get_customer_count(self, obj):
        if hasattr(obj, "customer_count"):
            return obj.customer_count
        return obj.customers.filter(created_by=obj.created_by).count()

    def get_has_pledges(self, obj):
        if hasattr(obj, "has_pledges"):
            return bool(obj.has_pledges)
        return obj.pledges.filter(customer__created_by=obj.created_by).exists()

    @staticmethod
    def _value_changed(current, incoming):
        if isinstance(current, Decimal) or isinstance(incoming, Decimal):
            if current is None or incoming is None:
                return current != incoming
            return Decimal(current) != Decimal(incoming)
        if isinstance(current, str) or isinstance(incoming, str):
            return (current or "").strip() != (str(incoming) if incoming is not None else "").strip()
        return current != incoming

    def to_representation(self, instance):
        data = super().to_representation(instance)
        terms = instance.pledge_terms()
        if terms:
            data.update(zip(
                ("upfront_percent", "upfront_days", "daily_percent", "daily_divisor"),
                (str(terms[0]), terms[1], str(terms[2]), terms[3]),
            ))
        return data

    def validate_phone(self, value):
        return validate_customer_phone(value)

    def validate_name(self, value):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            queryset = BusinessSource.objects.filter(
                created_by=request.user,
                name__iexact=value,
            )
            if self.instance:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise serializers.ValidationError(
                    "A business source with this name already exists."
                )
        return value

    def validate_email(self, value):
        return validate_customer_email(value)

    def validate(self, attrs):
        def current(field, default=""):
            return attrs.get(field, getattr(self.instance, field, default))

        kind = current("source_type", BusinessSource.Type.INDIVIDUAL)
        errors = {}
        request = self.context.get("request")
        from .models import can_manage_business_sources

        if self.instance is None and request is not None and not can_manage_business_sources(request.user):
            raise PermissionDenied("Only admins can create Business Sources.")
        legacy_create = self.context.get("legacy_customer_source") or (
            self.instance is None and "first_customer" in attrs
        )
        source_type_changed = self.instance is not None and kind != self.instance.source_type
        has_pledges = bool(self.instance is not None and self.instance.pledges.exists())
        if has_pledges:
            locked_fields = (
                "name",
                "source_type",
                "phone",
                "pan_vat_number",
                "market_segment",
                "email",
                "address",
                "interest_type",
                "interest_percentage",
                "interest_amount",
                "days",
                "upfront_percent",
                "upfront_days",
                "daily_percent",
                "daily_divisor",
                "monthly_interest_amount",
                "interest_credit_basis",
                "channel_type",
                "description",
            )
            changed = [
                field
                for field in locked_fields
                if field in attrs and self._value_changed(getattr(self.instance, field, None), attrs[field])
            ]
            if changed:
                raise serializers.ValidationError({
                    "non_field_errors": (
                        "This Business Source cannot be edited after pledges have been created for it. "
                        "Deactivate it instead if it should no longer be used."
                    ),
                })

        address_is_missing = not current("address").strip()
        if address_is_missing and not legacy_create and (
            self.instance is None or source_type_changed or "address" in attrs
        ):
            errors["address"] = "Address is required."

        if not legacy_create and kind == BusinessSource.Type.INDIVIDUAL and not current("phone"):
            errors["phone"] = "Phone is required for an Individual source."
        if not legacy_create and kind == BusinessSource.Type.DYNAMIC and not current("phone"):
            errors["phone"] = "Phone is required for a Dynamic source."
        if not legacy_create and kind == BusinessSource.Type.COMPANY and not current("pan_vat_number").strip():
            errors["pan_vat_number"] = "PAN/VAT number is required for a Company source."

        if kind == BusinessSource.Type.INDIVIDUAL:
            if "pan_vat_number" in attrs and attrs["pan_vat_number"].strip():
                errors["pan_vat_number"] = "PAN/VAT number is not used for an Individual source."
            elif source_type_changed:
                attrs["pan_vat_number"] = ""

        term_fields = ("upfront_percent", "upfront_days", "daily_percent", "daily_divisor")
        preset = BUSINESS_SOURCE_TERM_PRESETS.get(kind)
        if preset:
            for field, expected in zip(term_fields, preset):
                if field in attrs and attrs[field] not in (None, expected):
                    errors[field] = "This source type uses its fixed pledge interest preset."
                attrs.pop(field, None)
            if source_type_changed or self.instance is None:
                attrs.update(dict.fromkeys(term_fields, None))
        else:
            for field in term_fields:
                if current(field, None) is None:
                    errors[field] = f"{field.replace('_', ' ').capitalize()} is required for a Dynamic source."

        if self.instance is not None:
            old_terms = self.instance.pledge_terms()
            new_terms = preset or tuple(current(field, None) for field in term_fields)
            if old_terms != new_terms:
                reason = attrs.get("reason", "").strip()
                if len(reason) < 5:
                    errors["reason"] = "A reason of at least 5 characters is required when changing pledge terms."
                attrs["reason"] = reason

        config_fields = ("interest_type", "interest_percentage", "interest_amount", "days")
        config_was_submitted = any(field in attrs for field in config_fields)
        if kind in (BusinessSource.Type.INDIVIDUAL, BusinessSource.Type.COMPANY):
            if self.instance is None or source_type_changed:
                attrs.setdefault("interest_type", BusinessSource.InterestType.PERCENTAGE)
                attrs.setdefault("interest_percentage", Decimal("2.0000"))
                attrs.setdefault("interest_amount", None)
                attrs.setdefault("days", 15 if kind == BusinessSource.Type.COMPANY else 30)
        if config_was_submitted:
            interest_type = current("interest_type", None)
            percentage = current("interest_percentage", None)
            amount = current("interest_amount", None)
            days = current("days", None)
            if interest_type == BusinessSource.InterestType.PERCENTAGE and (percentage is None or amount is not None):
                errors["interest_percentage"] = "Provide a percentage and no fixed amount."
            elif interest_type == BusinessSource.InterestType.FIXED_AMOUNT and (amount is None or percentage is not None):
                errors["interest_amount"] = "Provide a fixed amount and no percentage."
            if days is None:
                errors["days"] = "Days must be a positive whole number."

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        initial_customer = validated_data.pop("first_customer", None)
        validated_data.pop("reason", None)
        source = BusinessSource.objects.create(**validated_data)
        from .source_customers import sync_source_customer
        sync_source_customer(source)
        # Keep the first customer and its source together if either insert fails.
        if initial_customer is not None:
            Customer.objects.create(
                business_source=source,
                created_by=source.created_by,
                customer_type=source.source_type,
                **initial_customer,
            )
        return source

    @transaction.atomic
    def update(self, instance, validated_data):
        validated_data.pop("first_customer", None)
        reason = validated_data.pop("reason", "").strip()
        old_terms = instance.pledge_terms()
        source = super().update(instance, validated_data)
        new_terms = source.pledge_terms()
        if old_terms != new_terms:
            edit_id = uuid4()
            fields = ("upfront_percent", "upfront_days", "daily_percent", "daily_divisor")
            for field, old_value, new_value in zip(fields, old_terms or (None,) * 4, new_terms or (None,) * 4):
                if old_value != new_value:
                    BusinessSourceTermEditLog.objects.create(
                        source=source,
                        edit_id=edit_id,
                        field=field,
                        old_value=str(old_value),
                        new_value=str(new_value),
                        changed_by=self.context["request"].user,
                        reason=reason,
                    )
        from .source_customers import sync_source_customer
        sync_source_customer(source)
        # Annotated counts may predate creation of the directory entry.
        if hasattr(source, "customer_count"):
            source.customer_count = source.customers.count()
        return source
