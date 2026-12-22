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
    GroupedVilla,
    GroupedVillaMember,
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


class WorkEntrySerializer(ModelCleanSerializer):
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


class InvoiceSerializer(ModelCleanSerializer):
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
    gift_type = serializers.ChoiceField(choices=IkaGift.GiftType.choices, required=True)
    gift_type_display = serializers.CharField(source="get_gift_type_display", read_only=True)

    class Meta(IKASerializer.Meta):
        model = IkaGift
        fields = IKASerializer.Meta.fields + ("gift_type", "gift_type_display")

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


class GroupedVillaMemberSerializer(serializers.ModelSerializer):
    house_name = serializers.CharField(source="house.name", read_only=True)

    class Meta:
        model = GroupedVillaMember
        fields = ("id", "house", "house_name", "xiliosta")


class GroupedVillaSerializer(serializers.ModelSerializer):
    members = GroupedVillaMemberSerializer(many=True, allow_empty=False)

    class Meta:
        model = GroupedVilla
        fields = ("id", "name", "members")

    def validate_members(self, members):
        if not members:
            raise serializers.ValidationError("Add at least one villa.")
        house_ids = [member["house"].pk for member in members]
        if len(house_ids) != len(set(house_ids)):
            raise serializers.ValidationError("A villa cannot appear twice in a group.")
        if any(member["xiliosta"] <= 0 for member in members):
            raise serializers.ValidationError("All xiliosta must be positive.")
        if sum(member["xiliosta"] for member in members) != 1000:
            raise serializers.ValidationError("Total xiliosta must equal 1000.")
        return members

    @transaction.atomic
    def create(self, validated_data):
        members = validated_data.pop("members")
        group = GroupedVilla.objects.create(**validated_data)
        GroupedVillaMember.objects.bulk_create([
            GroupedVillaMember(group=group, **member) for member in members
        ])
        return group

    @transaction.atomic
    def update(self, instance, validated_data):
        members = validated_data.pop("members", None)
        instance = GroupedVilla.objects.select_for_update().get(pk=instance.pk)
        instance = super().update(instance, validated_data)
        if members is not None:
            instance.members.all().delete()
            GroupedVillaMember.objects.bulk_create([
                GroupedVillaMember(group=instance, **member) for member in members
            ])
        return instance


