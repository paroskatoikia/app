from rest_framework import serializers

from copy import copy
from django.core.exceptions import ValidationError as DjangoValidationError


class ModelCleanSerializer(serializers.ModelSerializer):
    """Apply the same business rules in the API and Django admin."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        candidate = copy(self.instance) if self.instance is not None else self.Meta.model()
        for name, value in attrs.items():
            setattr(candidate, name, value)
        try:
            candidate.clean()
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                raise serializers.ValidationError({
                    ("non_field_errors" if key == "__all__" else key): value
                    for key, value in exc.message_dict.items()
                }) from exc
            raise serializers.ValidationError(exc.messages) from exc
        return attrs


from .models import (
    Customer,
    House,
    VillaProgram,
    Department,
    ServiceCategory,
    VillaServicePrice,
    Employee,
    EmployeeGroup,
    WorkEntry,
    ExtraCheck,
    Invoice,
    DepartmentCost,
    VillaFinancialSummary,
    DepartmentFinancialSummary,
)


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        exclude = ("is_confidential",)


class HouseSerializer(ModelCleanSerializer):
    customer_name = serializers.CharField(
        source="customer",
        read_only=True,
    )

    class Meta:
        model = House
        fields = "__all__"


class VillaProgramSerializer(ModelCleanSerializer):
    house_name = serializers.CharField(
        source="house",
        read_only=True,
    )

    class Meta:
        model = VillaProgram
        fields = "__all__"



class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = "__all__"


class ServiceCategorySerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(
        source="department",
        read_only=True,
    )

    class Meta:
        model = ServiceCategory
        fields = "__all__"


class VillaServicePriceSerializer(serializers.ModelSerializer):
    house_name = serializers.CharField(
        source="house",
        read_only=True,
    )
    service_name = serializers.CharField(
        source="service",
        read_only=True,
    )

    class Meta:
        model = VillaServicePrice
        fields = "__all__"


class EmployeeSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    department_name = serializers.CharField(
        source="department",
        read_only=True,
    )
    salary_rate = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = Employee
        fields = "__all__"

    def get_full_name(self, obj):
        return str(obj)


class EmployeeGroupSerializer(serializers.ModelSerializer):
    employees = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeGroup
        fields = ("id", "name", "employees", "is_active")
        read_only_fields = fields

    def get_employees(self, obj):
        return [employee.pk for employee in obj.employees.all() if employee.is_active]


class ExtraCheckSerializer(ModelCleanSerializer):
    house_name = serializers.CharField(source="house.name", read_only=True)
    customer_name = serializers.CharField(source="house.customer.name", read_only=True)

    class Meta:
        model = ExtraCheck
        fields = ("id", "house", "house_name", "customer_name", "check_date", "title", "description", "flat_fee", "created_at")
        read_only_fields = ("created_at",)




def _posted_shared_invoice(obj):
    charge = getattr(obj, "villa_shared_charge", None)
    return charge if charge is not None and charge.posted_at else None


def _posted_shared_work(obj):
    source = getattr(obj, "shared_villa_source", None)
    if source is None or not source.charge.posted_at:
        return None
    return source.charge


class WorkEntrySerializer(ModelCleanSerializer):
    shared_charge_id = serializers.SerializerMethodField()
    billing_scope = serializers.SerializerMethodField()
    extra_check_title = serializers.CharField(source="extra_check.title", read_only=True, default=None)
    special_project_title = serializers.CharField(source="special_project.title", read_only=True, default=None)
    ownership = serializers.ChoiceField(choices=(("company", "Company"), ("customer", "Customer")))
    ownership_display = serializers.CharField(source="get_ownership_display", read_only=True)
    employee_name = serializers.SerializerMethodField()
    house_name = serializers.CharField(
        source="house",
        read_only=True,
        allow_null=True,
    )
    service_name = serializers.CharField(
        source="service",
        read_only=True,
    )
    department_name = serializers.CharField(
        source="service.department",
        read_only=True,
    )

    total_company_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )
    gross_margin = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = WorkEntry
        fields = "__all__"
        extra_kwargs = {"service": {"required": False}}
        read_only_fields = [
            "employee_salary_type_snapshot",
            "employee_rate_snapshot",
            "employee_cost",
            "customer_hourly_rate_snapshot",
            "customer_charge",
            "created_at",
        ]

    def validate(self, attrs):
        # Clear an old override when explicitly switching back to hourly pricing.
        if attrs.get("is_special") is False and "special_fee" not in attrs:
            attrs["special_fee"] = None
        project = attrs.get("special_project", getattr(self.instance, "special_project", None))
        check = attrs.get("extra_check", getattr(self.instance, "extra_check", None))
        if project and check:
            raise serializers.ValidationError({"extra_check": "Select only one special work type."})
        if not project and not check and not attrs.get("service", getattr(self.instance, "service", None)):
            raise serializers.ValidationError({"service": "Select a service."})
        return super().validate(attrs)

    def get_employee_name(self, obj):
        return str(obj.employee)

    def get_shared_charge_id(self, obj):
        charge = _posted_shared_work(obj)
        return charge.pk if charge else None

    def get_billing_scope(self, obj):
        return "shared" if _posted_shared_work(obj) else obj.ownership


class InvoiceSerializer(ModelCleanSerializer):
    shared_charge_id = serializers.SerializerMethodField()
    billing_scope = serializers.SerializerMethodField()
    shared_allocated_amount = serializers.SerializerMethodField()
    shared_unallocated_amount = serializers.SerializerMethodField()
    ownership = serializers.ChoiceField(choices=(("company", "Company"), ("customer", "Customer")), required=False)
    special_project_title = serializers.CharField(source="special_project.title", read_only=True, default=None)
    special_project_billing_method = serializers.CharField(source="special_project.billing_method", read_only=True, default=None)
    special_project_house_name = serializers.CharField(source="special_project.house.name", read_only=True, default=None)
    project_cost_type_display = serializers.CharField(source="get_project_cost_type_display", read_only=True)
    ownership_display = serializers.CharField(source="get_ownership_display", read_only=True)
    department_name = serializers.CharField(
        source="department",
        read_only=True,
    )
    house_name = serializers.CharField(
        source="house",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Invoice
        fields = "__all__"


    def validate(self, attrs):
        project = attrs.get("special_project", getattr(self.instance, "special_project", None))
        if project is not None:
            if project.billing_method == "fixed":
                attrs.update(ownership="company", house=None)
            elif project.billing_method == "actual":
                attrs.update(ownership="customer", house=project.house)
            else:
                raise serializers.ValidationError({"special_project": "Invalid project billing method."})
            attrs["project_cost_type"] = attrs.get("project_cost_type", getattr(self.instance, "project_cost_type", "")) or "materials"
        else:
            if self.instance is None and "ownership" not in attrs:
                raise serializers.ValidationError({"ownership": "Select invoice ownership."})
            attrs["project_cost_type"] = ""
        return super().validate(attrs)


    def get_shared_charge_id(self, obj):
        charge = _posted_shared_invoice(obj)
        return charge.pk if charge else None

    def get_billing_scope(self, obj):
        return "shared" if _posted_shared_invoice(obj) else obj.ownership

    def get_shared_allocated_amount(self, obj):
        charge = _posted_shared_invoice(obj)
        return format(charge.total_amount - charge.unallocated_amount, ".2f") if charge else None

    def get_shared_unallocated_amount(self, obj):
        charge = _posted_shared_invoice(obj)
        return format(charge.unallocated_amount, ".2f") if charge else None


class DepartmentCostSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(
        source="department",
        read_only=True,
    )
    house_name = serializers.CharField(
        source="house",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = DepartmentCost
        fields = "__all__"


class VillaFinancialSummarySerializer(serializers.ModelSerializer):
    net_operating_profit = serializers.DecimalField(source="gross_margin", max_digits=14, decimal_places=2, read_only=True)
    house_name = serializers.CharField(
        source="house",
        read_only=True,
    )

    class Meta:
        model = VillaFinancialSummary
        fields = "__all__"
        read_only_fields = [
            field.name
            for field in VillaFinancialSummary._meta.fields
        ]


class DepartmentFinancialSummarySerializer(serializers.ModelSerializer):
    net_operating_profit = serializers.DecimalField(source="gross_margin", max_digits=14, decimal_places=2, read_only=True)
    department_name = serializers.CharField(
        source="department",
        read_only=True,
    )
    house_name = serializers.CharField(
        source="house",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = DepartmentFinancialSummary
        fields = "__all__"
        read_only_fields = [
            field.name
            for field in DepartmentFinancialSummary._meta.fields
        ]




from .models import Supplier, SupplierPayment, CustomerPayment


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"


class SupplierPaymentSerializer(ModelCleanSerializer):
    invoice_number = serializers.CharField(source="invoice.invoice_number", read_only=True, allow_null=True, default=None)
    supplier_name = serializers.CharField(
        source="supplier.name",
        read_only=True,
    )

    class Meta:
        model = SupplierPayment
        fields = "__all__"


class CustomerPaymentSerializer(ModelCleanSerializer):
    invoice_number = serializers.CharField(source="invoice.invoice_number", read_only=True, allow_null=True, default=None)
    customer_name = serializers.CharField(
        source="customer.name",
        read_only=True,
    )

    class Meta:
        model = CustomerPayment
        fields = "__all__"


from .models import HouseInspection, VisitAttachment
from django.db import transaction
from pathlib import Path


class VisitAttachmentSerializer(serializers.ModelSerializer):
    media_type = serializers.SerializerMethodField()

    class Meta:
        model = VisitAttachment
        fields = ("id", "file", "media_type", "created_at")
        read_only_fields = fields

    def get_media_type(self, obj):
        return "video" if Path(obj.file.name).suffix.lower() in {".mp4", ".mov", ".webm"} else "photo"


def validate_visit_uploads(files):
    if len(files) > 20:
        raise serializers.ValidationError("Maximum 20 attachments per record.")
    for upload in files:
        extension = Path(upload.name).suffix.lower()
        if extension not in {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".mp4", ".mov", ".webm"}:
            raise serializers.ValidationError("Unsupported attachment format.")
        limit = 50 if extension in {".mp4", ".mov", ".webm"} else 10
        if not upload.size or upload.size > limit * 1024 * 1024:
            raise serializers.ValidationError(f"Each file must be nonempty and at most {limit} MiB.")
    return files


class HouseInspectionSerializer(serializers.ModelSerializer):
    attachments = VisitAttachmentSerializer(many=True, read_only=True)
    attachment_files = serializers.ListField(
        child=serializers.FileField(), write_only=True, required=False, max_length=20
    )

    def validate_attachment_files(self, value):
        return validate_visit_uploads(value)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is not None and attrs.get("attachment_files"):
            raise serializers.ValidationError({"attachment_files": "Attachments may only be uploaded when creating a check."})
        return attrs

    def create(self, validated_data):
        uploads = validated_data.pop("attachment_files", [])
        saved_files = []
        try:
            with transaction.atomic():
                inspection = super().create(validated_data)
                if inspection.photo and validated_data.get("photo"):
                    saved_files.append((inspection.photo.storage, inspection.photo.name))
                for upload in uploads:
                    attachment = VisitAttachment(inspection=inspection, file=upload)
                    attachment.full_clean()
                    attachment.file.save(upload.name, upload, save=False)
                    saved_files.append((attachment.file.storage, attachment.file.name))
                    attachment.save()
                return inspection
        except Exception:
            for storage, name in saved_files:
                try:
                    storage.delete(name)
                except Exception:
                    pass  # Best-effort cleanup; storage is not transactional.
            raise

    def update(self, instance, validated_data):
        validated_data.pop("attachment_files", None)
        return super().update(instance, validated_data)

    house_name = serializers.CharField(
        source="house.name",
        read_only=True,
    )

    condition_display = serializers.CharField(
        source="get_condition_display",
        read_only=True,
    )

    customer_name = serializers.CharField(source="house.customer.name", read_only=True, default="")

    class Meta:
        model = HouseInspection
        fields = ("id", "house", "house_name", "inspection_date", "condition", "condition_display", "checked_by", "notes", "photo", "created_at", "attachments", "attachment_files", "reviewed_at", "reviewed_by", "customer_name")
        read_only_fields = [
            "created_at", "reviewed_at", "reviewed_by",
        ]

    def get_fields(self):
        fields = super().get_fields()
        from .permissions import is_technician
        request = self.context.get("request")
        if request is not None and is_technician(request.user):
            fields.pop("customer_name", None)
            fields["house"].queryset = House.objects.filter(
                is_company_property=False, customer__isnull=False
            )
            fields["checked_by"].read_only = True
            fields["checked_by"].required = False
        return fields

    def validate_inspection_date(self, value):
        from django.utils import timezone

        if value > timezone.now():
            raise serializers.ValidationError(
                "The inspection date cannot be in the future."
            )

        return value




from rest_framework import serializers

from .models import ImportantJobReminder


class ImportantJobReminderSerializer(
    serializers.ModelSerializer
):

    customer_name = serializers.StringRelatedField(
        source="customer",
        read_only=True,
    )

    days_remaining = serializers.IntegerField(
        read_only=True,
    )

    spare_days = serializers.IntegerField(
        read_only=True,
    )

    notification_days = serializers.FloatField(
        read_only=True,
    )

    recommended_start_date = serializers.DateField(
        read_only=True,
    )

    latest_start_date = serializers.DateField(
        read_only=True,
    )

    importance = serializers.CharField(
        read_only=True,
    )

    importance_score = serializers.IntegerField(
        read_only=True,
    )

    email_required = serializers.BooleanField(
        read_only=True,
    )

    is_overdue = serializers.BooleanField(
        read_only=True,
    )

    class Meta:

        model = ImportantJobReminder

        fields = [
            "id",
            "customer",
            "customer_name",
            "description",
            "deadline",
            "procedure_days",
            "days_remaining",
            "spare_days",
            "notification_days",
            "recommended_start_date",
            "latest_start_date",
            "importance",
            "importance_score",
            "email_required",
            "is_overdue",
            "completed",
            "completed_at",
            "last_notification_level",
            "last_notification_at",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "completed_at",
            "last_notification_level",
            "last_notification_at",
            "created_at",
            "updated_at",
        ]

from rest_framework import serializers
from .models import Company_Gas


class CompanyGasSerializer(serializers.ModelSerializer):

    employee_name = serializers.CharField(
        source="employee.__str__",
        read_only=True,
    )

    department_name = serializers.CharField(
        source="employee.department.name",
        read_only=True,
    )

    department_id = serializers.IntegerField(
        source="employee.department_id",
        read_only=True,
    )

    gas_type_display = serializers.CharField(
        source="get_gas_type_display",
        read_only=True,
    )

    class Meta:
        model = Company_Gas
        extra_kwargs = {"gas_type": {"required": False}}

        fields = [
            "id",
            "employee",
            "employee_name",
            "department_id",
            "department_name",
            "gas_type",
            "gas_type_display",
            "price_total",
            "date",
            "invoice_pdf",
            "notes",
        ]

    def create(self, validated_data):
        validated_data.setdefault("gas_type", "other")
        return super().create(validated_data)



from .models import IKA, IkaGift
from datetime import date
from django.utils import timezone

class MonthlyExpenseSerializer(serializers.ModelSerializer):
    month = serializers.IntegerField(min_value=1, max_value=12, write_only=True)
    period = serializers.DateField(read_only=True)
    employee_name = serializers.StringRelatedField(source="employee", read_only=True)

    def validate(self, attrs):
        month = attrs.pop("month", None)
        if month is not None:
            year = self.instance.period.year if self.instance else timezone.localdate().year
            attrs["period"] = date(year, month, 1)
        candidate = copy(self.instance) if self.instance else self.Meta.model()
        for key, value in attrs.items():
            setattr(candidate, key, value)
        try:
            candidate.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        return attrs

class IKASerializer(MonthlyExpenseSerializer):
    class Meta:
        model = IKA
        fields = ("id", "employee", "employee_name", "month", "period", "amount", "notes")

class IkaGiftSerializer(MonthlyExpenseSerializer):
    class Meta(IKASerializer.Meta):
        model = IkaGift

from .models import SpecialProject

class SpecialProjectSerializer(ModelCleanSerializer):
    project_number = serializers.CharField(read_only=True)
    house_name = serializers.CharField(source="house.name", read_only=True)
    customer_name = serializers.CharField(source="house.customer.name", read_only=True)
    completed = serializers.BooleanField(required=False)

    class Meta:
        model = SpecialProject
        fields = ("id", "project_number", "house", "house_name", "customer_name", "title", "description", "billing_method", "offer_amount", "hourly_charge", "completed", "start_date", "expected_completion_date", "completion_date", "notes", "created_at", "updated_at")
        read_only_fields = ("created_at", "updated_at", "completion_date")

    def to_representation(self, instance):
        # The existing status column is retained for migration compatibility.
        instance.completed = instance.status == SpecialProject.Status.COMPLETED
        return super().to_representation(instance)

    def validate(self, attrs):
        from django.utils import timezone
        completed = attrs.pop("completed", self.instance is not None and self.instance.status == SpecialProject.Status.COMPLETED)
        if self.instance:
            for field in ("house", "billing_method", "offer_amount", "hourly_charge"):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: "Agreed project terms cannot be changed."})
        attrs["status"] = SpecialProject.Status.COMPLETED if completed else SpecialProject.Status.ACCEPTED
        attrs["completion_date"] = (self.instance.completion_date if self.instance and self.instance.status == SpecialProject.Status.COMPLETED and self.instance.completion_date else timezone.localdate()) if completed else None
        return super().validate(attrs)



from .models import PendingInvoice


class PendingInvoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = PendingInvoice
        fields = (
            "id", "source", "attachment", "original_filename", "upload_key",
            "uploaded_by", "ocr_status", "suggested_supplier",
            "suggested_supplier_name", "suggested_tax_number",
            "suggested_invoice_number", "suggested_invoice_date",
            "suggested_amount", "review_notes", "registered_invoice",
            "confirmed_at", "confirmed_by", "created_at", "updated_at",
        )
        read_only_fields = fields


class PendingInvoiceUploadSerializer(serializers.Serializer):
    source = serializers.ChoiceField(choices=PendingInvoice.Source.choices, default=PendingInvoice.Source.UPLOAD)
    attachment = serializers.FileField(allow_empty_file=False)

    def validate_attachment(self, upload):
        if upload.size > 20 * 1024 * 1024:
            raise serializers.ValidationError("Maximum invoice size is 20 MiB.")
        extension = Path(upload.name).suffix.lower()
        header = upload.read(16)
        upload.seek(0)
        if not ((extension == ".pdf" and header.startswith(b"%PDF-")) or
                (extension in {".jpg", ".jpeg"} and header.startswith(b"\xff\xd8\xff")) or
                (extension == ".png" and header.startswith(b"\x89PNG\r\n\x1a\n"))):
            raise serializers.ValidationError("Upload a PDF, JPEG or PNG invoice.")
        return upload


class PendingInvoiceConfirmationSerializer(InvoiceSerializer):
    """The confirmation view supplies the original inbox attachment."""
    class Meta(InvoiceSerializer.Meta):
        read_only_fields = ("attachment", "created_at")


from .models import EmployeeAttendance


class EmployeeAttendanceSerializer(ModelCleanSerializer):
    employee_name = serializers.StringRelatedField(source='employee', read_only=True)

    class Meta:
        model = EmployeeAttendance
        fields = ('id', 'employee', 'employee_name', 'date', 'salary_type',
                  'status', 'hours', 'notes', 'updated_at')
        read_only_fields = ('id', 'employee_name', 'salary_type', 'updated_at')

    def validate(self, attrs):
        if self.instance is not None:
            for field in ('employee', 'date'):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: 'Cannot change the identity of an attendance record.'})
        return super().validate(attrs)

    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, 'message_dict') else exc.messages) from exc

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, 'message_dict') else exc.messages) from exc


# --------------------------------------------------
# SHARED VILLA CHARGES / ΚΟΙΝΟΧΡΗΣΤΑ
# --------------------------------------------------

from decimal import Decimal
from .models import VillaSharedCharge, VillaSharedAllocation


class VillaGroupSelectionInputSerializer(serializers.Serializer):
    # The selected villa is the anchor for discovering eligible groups.
    # The view must apply the existing exact-name/English visibility policy.
    house = serializers.IntegerField(min_value=1)
    language = serializers.CharField(required=False, default="el", max_length=10)
    name = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)


class VillaSharedAllocationInputSerializer(VillaGroupSelectionInputSerializer):
    group = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))
    method = serializers.ChoiceField(choices=VillaSharedCharge.Method.values, default="ownership")
    house_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=False,
        max_length=500,
    )
    excluded_policy = serializers.ChoiceField(
        choices=("redistribute", "retain"), required=False
    )
    custom_shares = serializers.DictField(
        child=serializers.DecimalField(
            max_digits=7, decimal_places=3,
            min_value=Decimal("0"), max_value=Decimal("1000"),
        ),
        required=False,
    )

    def validate(self, attrs):
        ids = attrs.get("house_ids")
        if ids is not None and len(ids) != len(set(ids)):
            raise serializers.ValidationError({"house_ids": "Each villa may appear only once."})
        method = attrs["method"]
        shares = attrs.get("custom_shares")
        if method == "custom":
            if not shares or len(shares) > 500:
                raise serializers.ValidationError({"custom_shares": "Enter a share for every selected villa."})
            # DictField keys are strings. Normalize only canonical positive IDs,
            # rejecting ambiguous keys and duplicate integer representations.
            normalized = {}
            for key, value in shares.items():
                try:
                    house_id = int(key)
                except (TypeError, ValueError):
                    raise serializers.ValidationError({"custom_shares": "Invalid villa ID."})
                if house_id <= 0 or str(house_id) != key or house_id in normalized:
                    raise serializers.ValidationError({"custom_shares": "Invalid or duplicate villa ID."})
                normalized[house_id] = value
            if ids is not None and set(normalized) != set(ids):
                raise serializers.ValidationError({"custom_shares": "Enter exactly one share for each selected villa."})
            if sum(normalized.values(), Decimal("0")) != Decimal("1000"):
                raise serializers.ValidationError({"custom_shares": "Custom shares must total 1000."})
            attrs["custom_shares"] = normalized
        elif shares is not None:
            raise serializers.ValidationError({"custom_shares": "Custom shares require custom allocation."})
        if method != "ownership" and "excluded_policy" in attrs:
            raise serializers.ValidationError({"excluded_policy": "This option only applies to ownership allocation."})
        return attrs


class VillaSharedWorkSourceInputSerializer(serializers.Serializer):
    employee = serializers.PrimaryKeyRelatedField(queryset=Employee.objects.filter(is_active=True))
    service = serializers.PrimaryKeyRelatedField(
        queryset=ServiceCategory.objects.exclude(name__in=("Construction Work", "Extra Check"))
    )
    work_date = serializers.DateField()
    hours = serializers.DecimalField(
        max_digits=8, decimal_places=2, min_value=Decimal("0.01"), max_value=Decimal("24")
    )
    description = serializers.CharField(required=False, default="", allow_blank=True, max_length=10000)


class VillaSharedWorkInputSerializer(serializers.Serializer):
    allocation = VillaSharedAllocationInputSerializer()
    entries = VillaSharedWorkSourceInputSerializer(many=True, allow_empty=False, max_length=50)
    description = serializers.CharField(required=False, default="", allow_blank=True, max_length=10000)

    def validate(self, attrs):
        rows = attrs["entries"]
        first = rows[0]
        employees = [row["employee"].pk for row in rows]
        if len(employees) != len(set(employees)):
            raise serializers.ValidationError({"entries": "Record each employee only once per shared job."})
        if any(row["service"].pk != first["service"].pk or row["work_date"] != first["work_date"] for row in rows):
            raise serializers.ValidationError({"entries": "All shared work entries must use the same service and date."})
        return attrs


class VillaSharedInvoiceInputSerializer(serializers.Serializer):
    # The view constructs the nested invoice object for JSON or from multipart
    # form fields. Only the original supplier invoice is stored.
    allocation = VillaSharedAllocationInputSerializer()
    invoice = serializers.DictField(allow_empty=False)

    def validate(self, attrs):
        source_data = attrs["invoice"]
        allowed = {"supplier", "invoice_number", "invoice_date", "amount", "department", "description", "attachment"}
        # Reject special project ownership and per-villa source data rather than
        # silently converting existing ordinary or unrelated customer invoices.
        unexpected = set(source_data) - allowed
        if unexpected:
            raise serializers.ValidationError({"invoice": "Shared invoices must use the original supplier invoice fields only."})
        total = attrs["allocation"]["amount"]
        if "amount" in source_data:
            amount_field = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))
            if amount_field.run_validation(source_data["amount"]) != total:
                raise serializers.ValidationError({"invoice": "The original invoice amount must equal the allocation total."})
        validated_source = InvoiceSerializer(
            data={**source_data, "amount": total, "ownership": "company", "house": None},
            context=self.context,
        )
        validated_source.is_valid(raise_exception=True)
        # The view calls .save() only inside the same transaction as the shared
        # charge posting service (including validation of group visibility).
        attrs["invoice_serializer"] = validated_source
        return attrs


class VillaSharedAllocationSerializer(serializers.ModelSerializer):
    """Individual posted customer ledger line. No other owners are exposed."""
    house_name = serializers.CharField(source="house.name", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    group_name = serializers.CharField(source="charge.group_name_snapshot", read_only=True)
    kind = serializers.CharField(source="charge.kind", read_only=True)
    charge_date = serializers.DateField(source="charge.charge_date", read_only=True)
    description = serializers.CharField(source="charge.description", read_only=True)
    department = serializers.IntegerField(source="charge.department_id", read_only=True)
    department_name = serializers.CharField(source="charge.department.name", read_only=True)
    invoice_id = serializers.IntegerField(source="charge.invoice_id", read_only=True, allow_null=True)
    invoice_number = serializers.CharField(source="charge.invoice.invoice_number", read_only=True, default=None, allow_null=True)
    supplier_name = serializers.CharField(source="charge.invoice.supplier.name", read_only=True, default=None, allow_null=True)

    class Meta:
        model = VillaSharedAllocation
        fields = (
            "id", "charge", "house", "house_name", "customer", "customer_name",
            "group_name", "kind", "charge_date", "description", "department",
            "department_name", "invoice_id", "invoice_number", "supplier_name", "amount",
        )
        read_only_fields = fields


class VillaSharedChargeSerializer(serializers.ModelSerializer):
    """Complete posted group result; restrict to authorized group operations."""
    group_name = serializers.CharField(source="group_name_snapshot", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    allocated_amount = serializers.SerializerMethodField()
    allocations = VillaSharedAllocationSerializer(many=True, read_only=True)
    work_entry_ids = serializers.SerializerMethodField()
    actual_employee_hours = serializers.SerializerMethodField()

    class Meta:
        model = VillaSharedCharge
        fields = (
            "id", "group", "group_name", "kind", "method", "excluded_policy",
            "department", "department_name", "charge_date", "description", "invoice",
            "total_amount", "allocated_amount", "unallocated_amount",
            "allocations", "work_entry_ids", "actual_employee_hours", "posted_at",
        )
        read_only_fields = fields

    def get_allocated_amount(self, obj):
        return format(obj.total_amount - obj.unallocated_amount, ".2f")

    def get_work_entry_ids(self, obj):
        return [source.work_entry_id for source in obj.work_sources.all()]

    def get_actual_employee_hours(self, obj):
        # The whole job's actual hours are reported once on the parent record,
        # not cloned onto each customer allocation or each employee row.
        return format(sum((source.work_entry.hours for source in obj.work_sources.all()), Decimal("0")), ".2f")
