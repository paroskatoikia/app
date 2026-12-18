from datetime import date
from decimal import Decimal

import nested_admin

from django.contrib import admin, messages
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.forms.models import BaseInlineFormSet
from django.utils import timezone
from django.utils.html import format_html

from .services import (
    rebuild_villa_financial_summaries,
    rebuild_department_financial_summaries,
    get_monthly_program_revenue,
    get_next_month,
    money,
)

from .models import (
    Ownership,
    Customer,
    CustomerPayment,
    House,
    VillaProgram,
    Department,
    ServiceCategory,
    VillaServicePrice,
    Employee,
    EmployeeAttendance,
    EmployeeGroup,
    IKA,
    Company_Gas,
    WorkEntry,
    Invoice,
    DepartmentCost,
    Supplier,
    SupplierPayment,
    VillaFinancialSummary,
    DepartmentFinancialSummary,
    HouseInfo,
    HouseTechnician,
    VisitAttachment,
    HouseWaterReading,
    HouseWaterTank,
    HouseWaterTankReading,
    HouseWaterDelivery,
    HouseWaterSourcePeriod,
    HouseWaterTariff,
    HouseWaterBill,
    HouseElectricityBill,
)


# ==================================================
# CUSTOMER PAYMENTS
# ==================================================

@admin.register(CustomerPayment)
class CustomerPaymentAdmin(admin.ModelAdmin):
    list_display = (
        "customer",
        "payment_date",
        "amount",
        "invoice",
        "reference",
        "has_receipt",
    )

    list_filter = (
        "customer",
        "payment_date",
    )

    search_fields = (
        "invoice__invoice_number",
        "invoice__supplier__name",
        "customer__name",
        "reference",
        "notes",
    )

    autocomplete_fields = ("customer",)

    def get_fields(self, request, obj=None):
        fields = ("customer", "payment_date", "amount", "reference", "receipt", "notes")
        return fields + ("invoice",) if obj and obj.invoice_id else fields

    def get_readonly_fields(self, request, obj=None):
        return ("invoice",) if obj and obj.invoice_id else ()

    ordering = ("-payment_date", "-id")


    @admin.display(boolean=True, description="Receipt")
    def has_receipt(self, obj):
        return bool(obj.receipt)




# ==================================================
# SUPPLIERS
# ==================================================

@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "tax_number",
        "phone",
        "email",
    )

    search_fields = (
        "name",
        "tax_number",
        "email",
    )

    ordering = ("name",)


# ==================================================
# VILLA PROGRAM INLINE
# ==================================================

class VillaProgramInlineFormSet(nested_admin.NestedInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        periods = {}
        for form in self.forms:
            data = getattr(form, "cleaned_data", {})
            if not data or data.get("DELETE") or not data.get("program_type"):
                continue
            start = data.get("start_date")
            end = data.get("end_date")
            first = (start.year, start.month) if start else (1, 1)
            last = (end.year, end.month) if end else (9999, 12)
            kind = data["program_type"]
            for previous_first, previous_last in periods.get(kind, []):
                if first <= previous_last and previous_first <= last:
                    raise ValidationError("Programs of the same type cannot overlap in a billing month.")
            periods.setdefault(kind, []).append((first, last))


class VillaProgramInline(nested_admin.NestedTabularInline):
    model = VillaProgram
    formset = VillaProgramInlineFormSet
    extra = 1

    fields = (
        "program_type",
        "price",
        "start_date",
        "end_date",
    )


# ==================================================
# CUSTOMER ADMIN + CUSTOMER BILLING CARD
# ==================================================

@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):

    list_filter = ("is_confidential",)

    list_display = (
        "name",
        "company_name",
        "email",
        "phone",
        "billing_balance",
    )

    search_fields = (
        "name",
        "company_name",
        "email",
        "phone",
    )

    readonly_fields = (
        "customer_billing_card",
    )

    fieldsets = (
        (
            "Customer information",
            {
                "fields": (
                    "name",
                    "company_name",
                    "email",
                    "phone",
                    "address",
                    "tax_number",
                    "notes",
                    "is_confidential",
                )
            },
        ),
        (
            "Customer Billing Card",
            {
                "fields": (
                    "customer_billing_card",
                ),
            },
        ),
    )

    def get_billing_totals(self, customer):
        """
        Calculate the customer's outstanding balance
        from the existing source records.

        Charges:
        - WorkEntry.customer_charge
        - WorkEntry.additional_charges
        - Customer material sales
        - VillaProgram monthly price
        - Villa-assigned supplier invoices

        Credits:
        - CustomerPayment.amount

        All amounts are calculated through today.
        """

        today = timezone.localdate()

        houses = list(customer.villas.filter(is_company_property=False))

        house_ids = [
            house.pk
            for house in houses
        ]

        # ------------------------------------------
        # WORK CHARGES
        # ------------------------------------------

        work_result = WorkEntry.objects.filter(
            ownership=Ownership.CUSTOMER,
            house_id__in=house_ids,
            work_date__lte=today,
        ).aggregate(
            total=Sum("customer_charge"),
            additional=Sum("additional_charges"),
        )

        work_total = money(work_result["total"])
        from .material_billing import material_total
        additional_total = money(work_result["additional"]) + material_total(house_ids, cutoff=today)

        # ------------------------------------------
        # REIMBURSABLE INVOICES
        # ------------------------------------------

        invoice_result = Invoice.objects.filter(
            ownership=Ownership.CUSTOMER,
            house_id__in=house_ids,
            invoice_date__lte=today,
        ).aggregate(
            total=Sum("amount")
        )

        invoice_total = money(invoice_result["total"])

        # ------------------------------------------
        # CUSTOMER PAYMENTS
        # ------------------------------------------

        payment_result = CustomerPayment.objects.filter(
            customer=customer,
            payment_date__lte=today,
        ).aggregate(
            total=Sum("amount")
        )

        payment_total = money(payment_result["total"])

        # ------------------------------------------
        # MONTHLY VILLA PROGRAMS
        # ------------------------------------------

        program_total = Decimal("0.00")
        undated_programs = []

        current_month = today.replace(day=1)

        for house in houses:

            programs = list(
                VillaProgram.objects.filter(house=house)
            )

            if not programs:
                continue

            # The villa creation month is used as the
            # provisional start for programs that do
            # not have an explicit start date.
            #
            # A program with a start_date uses its
            # actual starting month instead.

            villa_first_month = (
                timezone.localdate(house.created_at)
                .replace(day=1)
            )

            first_months = []

            for program in programs:

                if program.start_date:
                    first_months.append(
                        program.start_date.replace(day=1)
                    )
                else:
                    first_months.append(villa_first_month)

                    undated_programs.append(
                        f"{house.name}: "
                        f"{program.get_program_type_display()}"
                    )

            if not first_months:
                continue

            month = min(first_months)

            while month <= current_month:

                # Reuse the existing service function.
                # It charges the full monthly price
                # whenever the program overlaps a month.

                # For undated programs, exclude months
                # before the villa creation month.
                if month < villa_first_month:
                    dated_programs_total = Decimal("0.00")

                    for program in programs:
                        if (
                            program.start_date is not None
                            and program.start_date <=
                            get_month_end(month)
                            and (
                                program.end_date is None
                                or program.end_date >= month
                            )
                        ):
                            dated_programs_total += money(
                                program.price
                            )

                    program_total += dated_programs_total

                else:
                    program_total += (
                        get_monthly_program_revenue(
                            house,
                            month,
                        )
                    )

                month = get_next_month(month)

        program_total = money(program_total)

        # ------------------------------------------
        # TOTAL CUSTOMER CHARGES
        # ------------------------------------------

        total_charges = money(
            work_total
            + additional_total
            + program_total
            + invoice_total
        )

        # ------------------------------------------
        # OUTSTANDING BALANCE
        # ------------------------------------------

        balance = money(
            total_charges - payment_total
        )

        return {
            "work": work_total,
            "additional": additional_total,
            "programs": program_total,
            "invoices": invoice_total,
            "charges": total_charges,
            "payments": payment_total,
            "balance": balance,
            "undated_programs": undated_programs,
            "villa_count": len(houses),
        }

    @admin.display(description="Outstanding balance")
    def billing_balance(self, obj):

        totals = self.get_billing_totals(obj)

        return f"€{totals['balance']:,.2f}"

    @admin.display(description="Customer account")
    def customer_billing_card(self, obj):

        if not obj or not obj.pk:
            return "Save the customer to see billing details."

        totals = self.get_billing_totals(obj)

        warning = ""

        if totals["undated_programs"]:
            warning = format_html(
                "<p style='color:#b45309;'>"
                "<strong>Billing date warning:</strong> "
                "{} program(s) have no start date. "
                "Their charges are estimated from the "
                "villa creation month. Confirm their "
                "actual billing start dates before "
                "relying on this balance."
                "</p>",
                len(totals["undated_programs"]),
            )

        return format_html(
            "<div style='max-width:750px;"
            "line-height:2;padding:12px 0;'>"

            "<h2>Customer Billing Card</h2>"

            "<p><strong>Customer:</strong> {}</p>"

            "<p><strong>Managed villas:</strong> {}</p>"

            "<hr>"

            "<h3>Charges</h3>"

            "<p>Work charges: <strong>€{}</strong></p>"
            "<p>Additional charges (including materials): <strong>€{}</strong></p>"

            "<p>Monthly villa programs: "
            "<strong>€{}</strong></p>"

            "<p>Reimbursable villa invoices: "
            "<strong>€{}</strong></p>"

            "<hr>"

            "<p><strong>Total charges: €{}</strong></p>"

            "<h3>Payments</h3>"

            "<p>Total customer payments: "
            "<strong>€{}</strong></p>"

            "<hr>"

            "<h2>Outstanding balance: €{}</h2>"

            "<p style='color:#777;'>"
            "Balance includes charges and payments "
            "through today."
            "</p>"

            "{}"

            "</div>",

            obj.name,
            totals["villa_count"],
            f"{totals['work']:,.2f}",
            f"{totals['additional']:,.2f}",
            f"{totals['programs']:,.2f}",
            f"{totals['invoices']:,.2f}",
            f"{totals['charges']:,.2f}",
            f"{totals['payments']:,.2f}",
            f"{totals['balance']:,.2f}",
            warning,
        )


def get_month_end(month_start):
    """
    Return the final day of a calendar month.
    """
    from calendar import monthrange

    last_day = monthrange(
        month_start.year,
        month_start.month,
    )[1]

    return date(
        month_start.year,
        month_start.month,
        last_day,
    )


# ==================================================
# VILLA FINANCIAL SUMMARY INLINE
# ==================================================

class VillaFinancialSummaryInline(nested_admin.NestedTabularInline):
    model = VillaFinancialSummary

    extra = 0
    can_delete = False

    fields = (
        "period_type",
        "period_start",
        "work_revenue",
        "program_revenue",
        "material_revenue",
        "total_revenue",
        "employee_cost",
        "invoice_expenses",
        "company_invoice_cost",
        "ika_cost",
        "gas_cost",
        "material_purchase_cost",
        "other_department_cost",
        "total_cost",
        "net_operating_profit",
    )

    readonly_fields = fields

    @admin.display(description="Net Operating Profit")
    def net_operating_profit(self, obj):
        return obj.gross_margin



# ==================================================
# DEPARTMENT FINANCIAL SUMMARY INLINE
# ==================================================

class DepartmentFinancialSummaryInline(admin.TabularInline):
    model = DepartmentFinancialSummary
    fk_name = "department"

    extra = 0
    can_delete = False

    fields = (
        "house",
        "period_type",
        "period_start",
        "work_revenue",
        "program_revenue",
        "total_revenue",
        "employee_cost",
        "invoice_expenses",
        "company_invoice_cost",
        "ika_cost",
        "gas_cost",
        "other_department_cost",
        "total_cost",
        "net_operating_profit",
    )

    readonly_fields = fields

    @admin.display(description="Net Operating Profit")
    def net_operating_profit(self, obj):
        return obj.gross_margin



# ==================================================
# VILLA SERVICE PRICE INLINE
# ==================================================

class VillaServicePriceInline(nested_admin.NestedTabularInline):
    model = VillaServicePrice
    extra = 1


# ==================================================
# VILLA INFORMATION AND TANK INLINES
# ==================================================

class VillaHouseTechnicianInline(nested_admin.NestedTabularInline):
    model = HouseTechnician
    extra = 1
    fields = ("technician_type", "name", "phone", "company", "email", "is_primary", "notes")


class HouseInfoInline(nested_admin.NestedStackedInline):
    model = HouseInfo
    inlines = [VillaHouseTechnicianInline]
    extra = 1
    max_num = 1
    can_delete = False
    fieldsets = (
        ("Wi-Fi", {"fields": ("wifi_name", "wifi_password")}),
        ("Alarm", {"fields": ("alarm_code", "alarm_company", "alarm_phone")}),
        ("Water Supply — Παροχή Νερού", {"fields": ("water_meter_number", "water_supply_number")}),
        ("Electricity Supply — Παροχή Ρεύματος", {"fields": ("electricity_meter_number", "electricity_supply_number")}),
    )


class HouseWaterTankInline(nested_admin.NestedTabularInline):
    model = HouseWaterTank
    extra = 0
    fields = ("name", "capacity_litres", "minimum_level_litres", "notes")


# ==================================================
# VILLA ADMIN
# ==================================================

@admin.register(House)
class VillaAdmin(nested_admin.NestedModelAdmin):

    list_display = (
        "name",
        "customer",
        "area",
        "is_company_property",
        "monthly_program_revenue",
    )

    list_filter = ("customer__is_confidential", "customer__company_name", "area", "is_company_property")

    search_fields = (
        "name",
        "customer__name",
        "customer__company_name",
    )

    inlines = [
        VillaProgramInline,
        VillaServicePriceInline,
        HouseWaterTankInline,
        HouseInfoInline,
        VillaFinancialSummaryInline,
    ]

    actions = ["recalculate_finances", "copy_service_prices"]

    fieldsets = (
        (
            "Villa information",
            {
                "fields": (
                    "name",
                    "customer",
                    "is_company_property",
                    "area",
                    "description",
                )
            },
        ),
    )

    @admin.action(description="Copy service prices from another villa", permissions=["change"])
    def copy_service_prices(self, request, queryset):
        from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
        from django.core.exceptions import PermissionDenied
        from django.db import transaction
        from django.template.response import TemplateResponse
        from django.template import engines

        if not all(request.user.has_perm(f"core.{permission}_villaserviceprice")
                   for permission in ("view", "add")):
            raise PermissionDenied

        targets = queryset.filter(is_company_property=False, customer__isnull=False)
        companies = list(targets.order_by().values_list("customer__company_name", flat=True).distinct())
        if len(companies) != 1 or not companies[0].strip():
            self.message_user(request, "Select villas belonging to one non-empty company name.", messages.ERROR)
            return
        if targets.count() != queryset.count():
            self.message_user(request, "Select customer villas only.", messages.ERROR)
            return

        class CopyPricesForm(forms.Form):
            source = forms.ModelChoiceField(
                label="Copy prices from",
                queryset=House.objects.filter(customer__company_name=companies[0],
                    is_company_property=False, service_prices__isnull=False).distinct().order_by("name"),
            )

        confirmed = request.POST.get("confirm_copy") == "yes"
        form = CopyPricesForm(request.POST if confirmed else None)
        if confirmed and form.is_valid():
            source = form.cleaned_data["source"]
            with transaction.atomic():
                prices = list(source.service_prices.values_list("service_id", "hourly_price"))
                if not prices:
                    self.message_user(request, "Source villa has no service prices.", messages.ERROR)
                    return
                created = skipped = 0
                destination_ids = list(targets.exclude(pk=source.pk).values_list("pk", flat=True))
                for house_id in destination_ids:
                    for service_id, price in prices:
                        _, added = VillaServicePrice.objects.get_or_create(
                            house_id=house_id, service_id=service_id,
                            defaults={"hourly_price": price},
                        )
                        created += int(added)
                        skipped += int(not added)
            self.message_user(request, f"Created {created} service prices across {len(destination_ids)} destination villas. Kept {skipped} existing prices.", messages.SUCCESS)
            return

        template = engines["django"].from_string("""
            {% extends 'admin/base_site.html' %}
            {% block content %}
            <h1>Copy service prices — {{ company }}</h1>
            <p>All service prices from the source villa will be copied to the selected villas.
            Existing prices will not be overwritten. The source villa is skipped.</p>
            <form method="post">{% csrf_token %}
                {{ form.as_p }}
                <h2>Selected villas ({{ villas|length }})</h2>
                <ul>{% for villa in villas %}<li>{{ villa.name }} — {{ villa.customer.name }}</li>
                <input type="hidden" name="{{ checkbox_name }}" value="{{ villa.pk }}">
                {% endfor %}</ul>
                <input type="hidden" name="action" value="copy_service_prices">
                <input type="hidden" name="confirm_copy" value="yes">
                <input type="submit" value="Confirm copy">
                <a href="{{ request.get_full_path }}">Cancel</a>
            </form>
            {% endblock %}
        """)
        return TemplateResponse(request, template, {
            **self.admin_site.each_context(request),
            "title": "Copy service prices", "company": companies[0],
            "form": form, "villas": list(targets.select_related("customer")),
            "checkbox_name": ACTION_CHECKBOX_NAME, "opts": self.model._meta,
        })

    @admin.display(description="Monthly Program Revenue (€)")
    def monthly_program_revenue(self, obj):
        period = timezone.localdate().replace(day=1)
        return f"€{get_monthly_program_revenue(obj, period):,.2f}"

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context=extra_context)
        context = getattr(response, "context_data", None)
        if context and "cl" in context:
            period = timezone.localdate().replace(day=1)
            total = sum(
                (get_monthly_program_revenue(villa, period)
                 for villa in context["cl"].queryset.iterator()),
                Decimal("0.00"),
            )
            context["title"] = (
                f'{context["title"]} — Monthly Program Revenue '
                f'({period:%B %Y}): €{total:,.2f}'
            )
        return response

    @admin.action(
        description="Recalculate villa financial summaries"
    )
    def recalculate_finances(self, request, queryset):

        for villa in queryset:
            rebuild_villa_financial_summaries(villa)

        self.message_user(
            request,
            "Villa financial summaries recalculated successfully.",
        )


# ==================================================
# DEPARTMENT ADMIN
# ==================================================

@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):

    list_display = ("name",)

    search_fields = ("name",)

    inlines = [
        DepartmentFinancialSummaryInline,
    ]

    actions = ["recalculate_finances"]

    @admin.action(
        description="Recalculate department financial summaries"
    )
    def recalculate_finances(self, request, queryset):

        for department in queryset:
            rebuild_department_financial_summaries(
                department
            )

        self.message_user(
            request,
            "Department financial summaries recalculated successfully.",
        )


# ==================================================
# SERVICE CATEGORY ADMIN
# ==================================================

@admin.register(ServiceCategory)
class ServiceCategoryAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "department",
    )

    list_filter = ("department",)

    search_fields = (
        "name",
        "department__name",
    )


# ==================================================
# VILLA SERVICE PRICE ADMIN
# ==================================================

@admin.register(VillaServicePrice)
class VillaServicePriceAdmin(admin.ModelAdmin):

    list_display = (
        "house",
        "service",
        "hourly_price",
    )

    list_filter = (
        "house",
        "service__department",
        "service",
    )

    search_fields = (
        "house__name",
        "service__name",
    )


# ==================================================
# EMPLOYEE ADMIN
# ==================================================

class CompanyGasForm(forms.ModelForm):
    class Meta:
        model = Company_Gas
        fields = ("employee", "price_total", "date")

    def save(self, commit=True):
        if not self.instance.gas_type:
            self.instance.gas_type = "other"
        return super().save(commit=commit)


class CompanyGasInline(admin.TabularInline):
    model = Company_Gas
    form = CompanyGasForm
    fields = ("price_total", "date")
    extra = 0


from .models import IkaGift
from django.db import models, transaction
from calendar import month_name
from datetime import date


class MonthlyExpenseForm(forms.ModelForm):
    month = forms.TypedChoiceField(choices=[(i, month_name[i]) for i in range(1, 13)], coerce=int)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["month"].initial = self.instance.period.month if self.instance.period else timezone.localdate().month

    def clean(self):
        data = super().clean()
        if data.get("month"):
            year = self.instance.period.year if self.instance.period else timezone.localdate().year
            self.instance.period = date(year, data["month"], 1)
        return data


class MonthlyExpenseAdmin(admin.ModelAdmin):
    form = MonthlyExpenseForm
    fields = ("employee", "month", "amount", "notes")
    list_display = ("employee", "period", "amount")
    list_filter = ("period", "employee")
    search_fields = ("employee__first_name", "employee__last_name", "notes")

    def get_queryset(self, request):
        return super().get_queryset(request).filter(period__isnull=False)


@admin.register(IKA)
class IKAAdmin(MonthlyExpenseAdmin):
    pass


@admin.register(IkaGift)
class IkaGiftAdmin(MonthlyExpenseAdmin):
    pass


@admin.register(Company_Gas)
class CompanyGasAdmin(admin.ModelAdmin):
    form = CompanyGasForm
    fields = ("employee", "price_total", "date")
    list_display = ("employee", "price_total", "date")
    list_filter = ("date", "employee")
    date_hierarchy = "date"
    search_fields = ("employee__first_name", "employee__last_name", "notes")


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    inlines = [CompanyGasInline]

    list_display = (
        "first_name",
        "last_name",
        "department",
        "salary_type",
        "salary_rate",
        "is_active",
    )

    list_filter = (
        "department",
        "salary_type",
        "is_active",
    )

    search_fields = (
        "first_name",
        "last_name",
        "email",
        "phone",
    )

    fieldsets = (
        (
            "Personal Information",
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "email",
                    "phone",
                    "department",
                    "hire_date",
                    "is_active",
                )
            },
        ),
        (
            "Salary Information",
            {
                "fields": (
                    "salary_type",
                    "hourly_rate",
                    "daily_rate",
                    "monthly_salary",
                )
            },
        ),
        (
            "Additional Information",
            {
                "fields": ("notes",)
            },
        ),
    )


# ==================================================
# WORK ENTRY ADMIN
# ==================================================

class WorkEntryAdminForm(forms.ModelForm):
    class Meta:
        model = WorkEntry
        fields = "__all__"

    def clean(self):
        data = super().clean()
        if not data.get("is_special"):
            data["special_fee"] = None
        return data


@admin.register(WorkEntry)
class WorkEntryAdmin(admin.ModelAdmin):
    form = WorkEntryAdminForm

    list_display = (
        "work_date",
        "ownership",
        "employee",
        "house",
        "service",
        "hours",
        "is_special",
        "customer_hourly_rate_snapshot",
        "customer_charge",
        "additional_charges",
        "total_customer_charge_display",
        "employee_cost",
        "total_company_cost_display",
        "gross_profit_display",
    )

    list_filter = (
        "is_special",
        "ownership",
        "work_date",
        "employee",
        "house",
        "service",
        "service__department",
    )

    search_fields = (
        "employee__first_name",
        "employee__last_name",
        "house__name",
        "description",
        "additional_charges_notes",
    )

    date_hierarchy = "work_date"

    readonly_fields = (
        "employee_salary_type_snapshot",
        "employee_rate_snapshot",
        "employee_cost",
        "customer_hourly_rate_snapshot",
        "customer_charge",
        "total_customer_charge_display",
        "created_at",
    )

    fieldsets = (
        ("Work information", {"fields": (
            "ownership", "employee", "house", "service", "work_date", "hours", "description",
        )}),
        ("Special pricing", {"fields": ("is_special", "special_fee"),
            "description": "Flat customer charge for this individual entry. For group jobs, this is only the allocated share of the agreed fee."}),
        ("Additional charges", {"fields": (
            "additional_charges", "additional_charges_notes",
        )}),
        ("Financial information", {"fields": (
            "customer_hourly_rate_snapshot", "customer_charge",
            "total_customer_charge_display", "employee_salary_type_snapshot",
            "employee_rate_snapshot", "employee_cost", "created_at",
        )}),
    )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None:
            return fieldsets
        return tuple(
            (title, {**options, "fields": tuple(
                field for field in options["fields"] if field != "ownership"
            )})
            for title, options in fieldsets
        )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.ownership = Ownership.CUSTOMER
        super().save_model(request, obj, form, change)

    @admin.display(description="Total customer charge")
    def total_customer_charge_display(self, obj):
        if not obj or not obj.pk:
            return "Calculated after saving"
        return f"€{obj.total_customer_charge:,.2f}"

    @admin.display(description="Gross Profit")
    def gross_profit_display(self, obj):
        return obj.gross_margin

    @admin.display(description="Total company cost")
    def total_company_cost_display(self, obj):
        return obj.total_company_cost


# ==================================================

# INVOICE ADMIN
# ==================================================

class ConstructionInvoiceForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = "__all__"
        help_texts = {
            "special_project": "Optional. Fixed-price projects are company expenses; actual-hours projects are customer invoices. Ownership and villa are assigned automatically.",
            "project_cost_type": "For project invoices only; defaults to materials.",
        }

    def clean(self):
        data = super().clean()
        project = data.get("special_project")
        if project:
            data["ownership"] = Ownership.COMPANY if project.billing_method == "fixed" else Ownership.CUSTOMER
            data["house"] = None if project.billing_method == "fixed" else project.house
            data["project_cost_type"] = data.get("project_cost_type") or "materials"
        return data


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):

    list_display = (
        "ownership",
        "invoice_date",
        "supplier",
        "invoice_number",
        "department",
        "house",
        "amount",
        "special_project",
        "project_cost_type",
    )

    list_filter = (
        "ownership",
        "project_cost_type",
        "invoice_date",
        "department",
        "house",
    )

    search_fields = (
        "supplier__name",
        "invoice_number",
        "description",
        "department__name",
        "house__name",
        "special_project__title",
    )

    autocomplete_fields = ("house", "supplier", "department", "special_project")
    list_select_related = ("house", "supplier", "department", "special_project")
    form = ConstructionInvoiceForm

    def get_search_results(self, request, queryset, search_term):
        queryset, distinct = super().get_search_results(request, queryset, search_term)
        if request.GET.get("field_name") == "invoice":
            scope = {"customerpayment": Ownership.CUSTOMER}.get(request.GET.get("model_name"))
            if scope and request.GET.get("app_label") == "core":
                queryset = queryset.filter(ownership=scope)
        return queryset, distinct

    date_hierarchy = "invoice_date"


# ==================================================
# DEPARTMENT COST ADMIN
# ==================================================

@admin.register(DepartmentCost)
class DepartmentCostAdmin(admin.ModelAdmin):

    list_display = (
        "cost_date",
        "department",
        "house",
        "description",
        "amount",
    )

    list_filter = (
        "cost_date",
        "department",
        "house",
    )

    search_fields = (
        "description",
        "department__name",
        "house__name",
        "notes",
    )

    date_hierarchy = "cost_date"


# ==================================================
# SUPPLIER PAYMENTS
# ==================================================

@admin.register(SupplierPayment)
class SupplierPaymentAdmin(admin.ModelAdmin):

    list_display = (
        "supplier",
        "payment_date",
        "amount",
        "invoice",
        "reference",
        "has_receipt",
    )

    list_filter = (
        "supplier",
        "payment_date",
    )

    search_fields = (
        "invoice__invoice_number",
        "invoice__supplier__name",
        "supplier__name",
        "reference",
        "notes",
    )

    autocomplete_fields = ("supplier", "invoice")

    ordering = ("-payment_date", "-id")



    @admin.display(boolean=True, description="Receipt")
    def has_receipt(self, obj):
        return bool(obj.receipt)



# ==================================================
# VILLA PROPERTY INFORMATION AND CONTACTS
# ==================================================

class HouseTechnicianInline(admin.TabularInline):
    model = HouseTechnician
    extra = 1
    fields = ("technician_type", "name", "phone", "company", "email", "is_primary", "notes")


@admin.register(HouseInfo)
class HouseInfoAdmin(admin.ModelAdmin):
    list_display = ("house", "wifi_name", "alarm_company", "alarm_phone")
    search_fields = (
        "house__name", "house__customer__name", "wifi_name", "alarm_company",
        "water_meter_number", "water_supply_number",
        "electricity_meter_number", "electricity_supply_number",
    )
    autocomplete_fields = ("house",)
    inlines = [HouseTechnicianInline]
    fieldsets = (
        ("Villa", {"fields": ("house",)}),
        ("Wi-Fi (authorized staff only)", {"fields": ("wifi_name", "wifi_password")}),
        ("Alarm (authorized staff only)", {"fields": ("alarm_code", "alarm_company", "alarm_phone")}),
        ("Water Supply — Παροχή Νερού", {"fields": ("water_meter_number", "water_supply_number")}),
        ("Electricity Supply — Παροχή Ρεύματος", {"fields": ("electricity_meter_number", "electricity_supply_number")}),
    )


@admin.register(HouseTechnician)
class HouseTechnicianAdmin(admin.ModelAdmin):
    list_display = ("name", "technician_type", "house_info", "phone", "company", "is_primary")
    list_filter = ("technician_type", "is_primary")
    search_fields = ("name", "phone", "company", "house_info__house__name")
    autocomplete_fields = ("house_info",)


# ==================================================
# WATER: MUNICIPAL METER AND SOURCE SWITCHES
# ==================================================

class VisitAttachmentInline(admin.TabularInline):
    model = VisitAttachment
    fields = ("file", "created_at")
    readonly_fields = ("file", "created_at")
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class InspectionAttachmentInline(VisitAttachmentInline):
    fk_name = "inspection"


class WaterReadingAttachmentInline(VisitAttachmentInline):
    fk_name = "water_reading"


class TankReadingAttachmentInline(VisitAttachmentInline):
    fk_name = "tank_reading"


@admin.register(HouseWaterReading)
class HouseWaterReadingAdmin(admin.ModelAdmin):
    def changelist_view(self, request, extra_context=None):
        from django.urls import reverse
        response = super().changelist_view(request, extra_context)
        if getattr(response, 'context_data', None) and request.user.is_superuser:
            response.context_data['title'] = format_html('{} — <a href="{}">Bulk import CSV</a>', response.context_data['title'], reverse('admin:core_water_csv'))
        return response

    def get_urls(self):
        from django.urls import path
        return [path('bulk-import/', self.admin_site.admin_view(self.bulk_import), name='core_water_csv')] + super().get_urls()

    def bulk_import(self, request):
        import csv, io
        import unicodedata
        def normalize(value):
            value = unicodedata.normalize('NFKD', str(value or '').casefold())
            return ''.join(c for c in value if not unicodedata.combining(c) and not c.isspace())
        from datetime import datetime, time
        from zoneinfo import ZoneInfo
        from django.core import signing
        from django.core.exceptions import PermissionDenied
        from django.template import engines
        from django.template.response import TemplateResponse
        from django.db import transaction, IntegrityError
        from django.urls import reverse
        if not request.user.is_superuser or not self.has_add_permission(request):
            raise PermissionDenied
        class UploadForm(forms.Form):
            csv_file = forms.FileField()
        form = UploadForm(request.POST or None, request.FILES or None)
        rows, results, token, error, done = [], [], '', '', False
        confirm = request.POST.get('confirm') == 'yes'
        salt = 'core.water_csv.v1'
        if request.method == 'POST':
            try:
                if confirm:
                    payload = signing.loads(request.POST.get('token', ''), salt=salt, max_age=1800)
                    if payload['user'] != request.user.pk:
                        raise ValueError('Preview belongs to another user.')
                    rows = payload['rows']
                elif form.is_valid():
                    upload = form.cleaned_data['csv_file']
                    if upload.size > 500000:
                        raise ValueError('CSV exceeds 500 KB.')
                    reader = csv.DictReader(io.StringIO(upload.read().decode('utf-8-sig')))
                    required = {'company','area','villa_name','customer_name','meter_number','reading_date','reading','status'}
                    if not required.issubset(reader.fieldnames or []):
                        raise ValueError('CSV headers do not match the required format.')
                    rows = [{k: (r.get(k) or '').strip() for k in required} for r in reader]
                    if not rows or len(rows) > 1000:
                        raise ValueError('Upload 1 to 1000 rows.')
                if rows:
                    tz = ZoneInfo('Europe/Athens')
                    houses = list(House.objects.filter(is_company_property=False, customer__isnull=False).select_related('customer'))
                    seen = set()
                    with transaction.atomic():
                        if confirm:
                            list(House.objects.select_for_update().filter(pk__in=[h.pk for h in houses]).order_by('pk').values_list('pk', flat=True))
                        pending = []
                        for row in rows:
                            result = dict(row)
                            results.append(result)
                            result['outcome'] = 'Skipped: flagged or unmatched'
                            if row['status'].lower() != 'ready':
                                continue
                            matches = [h for h in houses if normalize(h.name) == normalize(row['villa_name']) and normalize(h.area) == normalize(row['area']) and normalize(h.customer.name) == normalize(row['customer_name']) and normalize(h.customer.company_name) == normalize(row['company'])]
                            if not matches:
                                candidates = [h for h in houses if normalize(h.name) == normalize(row['villa_name']) and normalize(h.customer.name) == normalize(row['customer_name'])]
                                if len(candidates) == 1:
                                    candidate = candidates[0]
                                    result['outcome'] = 'Skipped: company or area differs (database: ' + str(candidate.customer.company_name) + ' / ' + str(candidate.area) + ')'
                                    continue
                            if len(matches) != 1:
                                result['outcome'] = 'Skipped: villa missing or ambiguous'
                                continue
                            h = matches[0]
                            registered = HouseInfo.objects.filter(house=h).values_list('water_meter_number', flat=True).first()
                            if registered and registered.strip() != row['meter_number']:
                                result['outcome'] = 'Skipped: meter mismatch'
                                continue
                            try:
                                day = date.fromisoformat(row['reading_date'])
                                value = forms.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0')).clean(row['reading'])
                                if day > timezone.localdate():
                                    raise ValueError('Future date')
                            except (ValueError, ValidationError):
                                result['outcome'] = 'Skipped: invalid date or reading'
                                continue
                            key = (h.pk, day)
                            if key in seen:
                                result['outcome'] = 'Skipped: repeated CSV date'
                                continue
                            seen.add(key)
                            existing = list(HouseWaterReading.objects.filter(house=h, reading_date__date=day).values_list('meter_litres', flat=True))
                            if existing:
                                result['outcome'] = 'Already exists' if all(v == value for v in existing) else 'Skipped: existing date conflict'
                                continue
                            obj = HouseWaterReading(house=h, reading_date=datetime.combine(day, time(0), tzinfo=tz), meter_litres=value, notes='CSV import; original meter number '+row['meter_number']+'; time unknown; raw reading without conversion.')
                            obj.full_clean(validate_unique=False, validate_constraints=False)
                            pending.append(obj)
                            result['outcome'] = 'Imported' if confirm else 'Ready to import'
                        if confirm:
                            for obj in pending:
                                obj.save()
                            done = True
                    if not confirm:
                        token = signing.dumps({'user':request.user.pk,'rows':rows}, salt=salt, compress=True)
            except (ValueError, UnicodeError, csv.Error, signing.BadSignature, ValidationError, IntegrityError) as exc:
                error = 'Import stopped. No readings saved. ' + str(exc)
                results, token = [], ''
        template = engines['django'].from_string('''
        {% extends "admin/base_site.html" %}{% block content %}
        <p><a href="{{ back }}">Back to water readings</a></p>
        <p>Raw meter values are saved without conversion in the existing litres field. Only rows marked ready are eligible. Dates use midnight Athens time because the original time is unknown.</p>
        {% if error %}<p class="errornote">{{ error }}</p>{% endif %}
        {% if done %}<h2>Import complete: {{ count }} saved</h2>{% endif %}
        <form method="post" enctype="multipart/form-data">{% csrf_token %}{{ form.as_p }}<input type="submit" value="Preview CSV"></form>
        {% if results %}<h2>{{ count }} eligible / imported readings</h2>
        <table><thead><tr><th>Villa</th><th>Customer</th><th>Date</th><th>Meter</th><th>Reading</th><th>Result</th></tr></thead><tbody>
        {% for r in results %}<tr><td>{{ r.villa_name }}</td><td>{{ r.customer_name }}</td><td>{{ r.reading_date }}</td><td>{{ r.meter_number }}</td><td>{{ r.reading }}</td><td>{{ r.outcome }}</td></tr>{% endfor %}</tbody></table>{% endif %}
        {% if token and count %}<form method="post">{% csrf_token %}<input type="hidden" name="token" value="{{ token }}"><input type="hidden" name="confirm" value="yes"><input type="submit" value="Confirm import of eligible readings"></form>{% endif %}
        {% endblock %}''')
        return TemplateResponse(request, template, {**self.admin_site.each_context(request), 'title':'Bulk import water measurements', 'form':form,'results':results,'token':token,'error':error,'done':done,'count':sum(r['outcome'] in ('Imported','Ready to import') for r in results),'back':reverse('admin:core_housewaterreading_changelist')})

    inlines = [WaterReadingAttachmentInline]
    list_display = ("house", "reading_date", "meter_litres", "consumed_since_previous", "daily_average", "checked_by")
    list_filter = ("house", "reading_date")
    search_fields = ("house__name", "checked_by", "notes")
    autocomplete_fields = ("house",)
    date_hierarchy = "reading_date"
    readonly_fields = ("consumed_since_previous", "daily_average", "created_at")

    @admin.display(description="Consumed since previous (L)")
    def consumed_since_previous(self, obj):
        if not obj.pk:
            return "—"
        value = obj.consumption_litres
        return f"{value:,.2f} L" if value is not None else "—"

    @admin.display(description="Average per day (L)")
    def daily_average(self, obj):
        if not obj.pk:
            return "—"
        value = obj.daily_average_litres
        return f"{value:,.2f} L/day" if value is not None else "—"


@admin.register(HouseWaterSourcePeriod)
class HouseWaterSourcePeriodAdmin(admin.ModelAdmin):
    list_display = ("house", "source", "started_at", "ended_at", "currently_active")
    list_filter = ("source", "house", "started_at")
    search_fields = ("house__name", "notes")
    autocomplete_fields = ("house",)
    date_hierarchy = "started_at"

    @admin.display(boolean=True, description="Active")
    def currently_active(self, obj):
        return obj.ended_at is None


# ==================================================
# WATER: TANKS, VISUAL CHECKS, AND DELIVERIES
# ==================================================

class HouseWaterTankReadingInline(admin.TabularInline):
    model = HouseWaterTankReading
    extra = 0
    fields = ("reading_date", "visual_level", "checked_by", "notes")
    show_change_link = True


@admin.register(HouseWaterTank)
class HouseWaterTankAdmin(admin.ModelAdmin):
    list_display = ("house", "name", "capacity_litres", "minimum_level_litres", "latest_visual_level")
    list_filter = ("house",)
    search_fields = ("house__name", "name")
    autocomplete_fields = ("house",)
    inlines = [HouseWaterTankReadingInline]

    @admin.display(description="Last visual check")
    def latest_visual_level(self, obj):
        reading = obj.level_readings.order_by("-reading_date", "-pk").first()
        return reading.get_visual_level_display() if reading else "Not checked"


@admin.register(HouseWaterTankReading)
class HouseWaterTankReadingAdmin(admin.ModelAdmin):
    inlines = [TankReadingAttachmentInline]
    list_display = ("tank", "reading_date", "visual_level", "estimated_remaining", "checked_by")
    list_filter = ("visual_level", "reading_date")
    search_fields = ("tank__house__name", "tank__name", "checked_by")
    autocomplete_fields = ("tank",)
    date_hierarchy = "reading_date"
    readonly_fields = ("estimated_remaining",)

    @admin.display(description="Estimated remaining (not measured)")
    def estimated_remaining(self, obj):
        if not obj.pk:
            return "—"
        value = obj.estimated_litres
        return f"~{value:,.0f} L (visual estimate)" if value is not None else "Unknown"


@admin.register(HouseWaterDelivery)
class HouseWaterDeliveryAdmin(admin.ModelAdmin):
    list_display = ("delivery_date", "tank", "supplier_name", "litres_delivered", "water_cost", "delivery_fee", "total_amount", "effective_unit_price", "invoice_pdf")
    list_filter = ("delivery_date", "tank__house")
    search_fields = ("tank__house__name", "supplier_name", "supplier_phone", "notes")
    autocomplete_fields = ("tank",)
    date_hierarchy = "delivery_date"
    readonly_fields = ("effective_unit_price",)

    @admin.display(description="Effective €/L")
    def effective_unit_price(self, obj):
        if not obj.pk:
            return "—"
        value = obj.price_per_litre
        return f"€{value:,.4f}" if value is not None else "—"


class HouseWaterTariffCubicMeterForm(forms.ModelForm):
    """Admin uses m³ while existing storage and calculations remain in litres."""

    from_cubic_meters = forms.DecimalField(
        label="From (m³ / 1,000 litres)", min_value=Decimal("0"),
        max_digits=11, decimal_places=3,
    )
    to_cubic_meters = forms.DecimalField(
        label="To (m³ / 1,000 litres) — blank for unlimited",
        required=False, min_value=Decimal("0"), max_digits=11, decimal_places=3,
    )

    class Meta:
        model = HouseWaterTariff
        fields = ("price_per_1000_litres",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["from_cubic_meters"].initial = self.instance.from_litres / Decimal("1000")
            if self.instance.to_litres is not None:
                self.fields["to_cubic_meters"].initial = self.instance.to_litres / Decimal("1000")

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("from_cubic_meters")
        end = cleaned.get("to_cubic_meters")
        if start is None:
            return cleaned
        if end is not None and end <= start:
            self.add_error("to_cubic_meters", "To must be greater than From.")
            return cleaned
        from_litres = start * Decimal("1000")
        to_litres = end * Decimal("1000") if end is not None else None
        for other in HouseWaterTariff.objects.exclude(pk=self.instance.pk):
            if (to_litres is None or other.from_litres < to_litres) and (
                other.to_litres is None or from_litres < other.to_litres
            ):
                self.add_error("from_cubic_meters", "This bracket overlaps an existing bracket.")
                break
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.from_litres = self.cleaned_data["from_cubic_meters"] * Decimal("1000")
        end = self.cleaned_data["to_cubic_meters"]
        instance.to_litres = end * Decimal("1000") if end is not None else None
        if commit:
            instance.save()
            self.save_m2m()
        return instance


@admin.register(HouseWaterTariff)
class HouseWaterTariffAdmin(admin.ModelAdmin):
    form = HouseWaterTariffCubicMeterForm
    list_display = ("from_m3", "to_m3", "price_per_1000_litres")
    ordering = ("from_litres",)
    fields = ("from_cubic_meters", "to_cubic_meters", "price_per_1000_litres")

    @admin.display(description="From (m³)", ordering="from_litres")
    def from_m3(self, obj):
        return obj.from_litres / Decimal("1000")

    @admin.display(description="To (m³)", ordering="to_litres")
    def to_m3(self, obj):
        return obj.to_litres / Decimal("1000") if obj.to_litres is not None else "Unlimited"


# ==================================================
# UTILITIES: WATER AND ELECTRICITY INVOICES
# ==================================================
@admin.register(HouseWaterBill)

class HouseWaterBillAdmin(admin.ModelAdmin):
    list_display = (
        "house", "meter_number", "supply_number", "billing_from", "billing_to",
        "billed_litres", "total_amount", "invoice_pdf",
    )
    list_filter = ("house", "billing_to")
    search_fields = (
        "house__name", "house__customer__name", "meter_number",
        "supply_number", "invoice_number", "notes",
    )
    autocomplete_fields = ("house",)
    date_hierarchy = "billing_to"
    fields = (
        "house", "meter_number", "supply_number", "billing_from", "billing_to",
        "invoice_date", "invoice_number", "meter_start_litres",
        "meter_end_litres", "billed_litres", "total_amount", "invoice_pdf", "notes",
    )


@admin.register(HouseElectricityBill)
class HouseElectricityBillAdmin(admin.ModelAdmin):
    list_display = (
        "house", "meter_number", "supply_number", "provider_name",
        "billing_from", "billing_to", "consumption_kwh", "total_amount", "invoice_pdf",
    )
    list_filter = ("house", "billing_to")
    search_fields = (
        "house__name", "house__customer__name", "meter_number",
        "supply_number", "invoice_number", "provider_name", "notes",
    )
    autocomplete_fields = ("house",)
    date_hierarchy = "billing_to"
    fields = (
        "house", "meter_number", "supply_number", "provider_name",
        "billing_from", "billing_to", "invoice_date", "invoice_number",
        "consumption_kwh", "total_amount", "invoice_pdf", "notes",
    )


# ==================================================
# MUNICIPAL WATER BILLING CYCLES (TARIFF RESET DATES)
# ==================================================





from .models import HouseInspection


@admin.register(HouseInspection)
class HouseInspectionAdmin(admin.ModelAdmin):
    inlines = [InspectionAttachmentInline]
    list_display = (
        "house",
        "inspection_date",
        "checked_by",
        "condition",
    )

    list_filter = (
        "condition",
        "inspection_date",
        "house",
    )

    search_fields = (
        "house__name",
        "checked_by",
        "notes",
    )

    date_hierarchy = "inspection_date"
    ordering = ("-inspection_date",)




from django.utils.html import format_html
from .models import ImportantJobReminder


@admin.register(ImportantJobReminder)
class ImportantJobReminderAdmin(admin.ModelAdmin):

    list_display = (
        "deadline",
        "customer",
        "description",
        "procedure_days",
        "days_remaining",
        "recommended_start_date",
        "importance_display",
        "completed",
    )

    list_editable = (
        "completed",
    )

    list_filter = (
        "completed",
        "deadline",
        "customer",
    )

    search_fields = (
        "description",
        "customer__name",
    )

    ordering = (
        "completed",
        "deadline",
    )

    date_hierarchy = "deadline"

    list_per_page = 50

    readonly_fields = (
        "days_remaining",
        "recommended_start_date",
        "latest_start_date",
        "spare_days",
        "importance_display",
        "completed_at",
        "last_notification_level",
        "last_notification_at",
        "created_at",
        "updated_at",
    )

    fieldsets = (
        (
            "Job information",
            {
                "fields": (
                    "customer",
                    "description",
                    "deadline",
                    "procedure_days",
                )
            },
        ),
        (
            "Importance and schedule",
            {
                "fields": (
                    "importance_display",
                    "days_remaining",
                    "recommended_start_date",
                    "latest_start_date",
                    "spare_days",
                )
            },
        ),
        (
            "Completion",
            {
                "fields": (
                    "completed",
                    "completed_at",
                )
            },
        ),
        (
            "Email notifications",
            {
                "fields": (
                    "last_notification_level",
                    "last_notification_at",
                )
            },
        ),
        (
            "History",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    actions = [
        "mark_completed",
        "mark_pending",
    ]

    @admin.display(description="Importance")
    def importance_display(self, obj):

        if not obj or not obj.deadline or not obj.procedure_days:
            return "Calculated after saving"

        colors = {
            "normal": "#16a34a",
            "important": "#ca8a04",
            "urgent": "#ea580c",
            "critical": "#dc2626",
            "overdue": "#991b1b",
            "completed": "#64748b",
        }

        level = obj.importance

        return format_html(
            '<span style="background:{};'
            'color:white;padding:5px 10px;'
            'border-radius:5px;font-weight:bold;">'
            '{}</span>',
            colors.get(level, "#64748b"),
            level.upper(),
        )

    @admin.action(
        description="Mark selected jobs as completed"
    )
    def mark_completed(self, request, queryset):

        count = 0

        for job in queryset.filter(completed=False):
            job.completed = True
            job.save()
            count += 1

        self.message_user(
            request,
            f"{count} jobs completed.",
        )

    @admin.action(
        description="Reopen selected jobs"
    )
    def mark_pending(self, request, queryset):

        count = 0

        for job in queryset.filter(completed=True):
            job.completed = False
            job.save()
            count += 1

        self.message_user(
            request,
            f"{count} jobs reopened.",
        )


from .models import GroupedWorkEntry

from datetime import date
from django import forms
from django.db import models
from django.utils.html import format_html

from .models import GroupedWorkEntry


class WorkEntryMonthFilter(admin.SimpleListFilter):
    title = "Billing month"
    parameter_name = "billing_month"

    def lookups(self, request, model_admin):
        months = model_admin.get_queryset(request).dates(
            "work_date", "month", order="DESC"
        )

        return [
            (month.strftime("%Y-%m"), month.strftime("%B %Y"))
            for month in months
        ]

    def queryset(self, request, queryset):
        if self.value():
            try:
                month = date.fromisoformat(self.value() + "-01")
            except ValueError:
                return queryset.none()

            return queryset.filter(
                work_date__year=month.year,
                work_date__month=month.month,
            )

        return queryset

@admin.register(GroupedWorkEntry)
class GroupedWorkEntryAdmin(WorkEntryAdmin):

    def changelist_view(self, request, extra_context=None):
        if request.method == "POST":
            from .signals import batch_financial_refresh
            with batch_financial_refresh():
                return super().changelist_view(request, extra_context)
        return super().changelist_view(request, extra_context)


    change_list_template = "admin/change_list.html"

    formfield_overrides = {
        models.TextField: {
            "widget": forms.Textarea(
                attrs={
                    "rows": 2,
                    "cols": 30,
                }
            )
        },
    }

    list_display = (
        "work_date",
        "ownership",
        "employee",
        "compact_service",
        "hours",
        "description",
        "additional_charges",
        "additional_charges_notes",
        "total_customer_charge_display",
    )

    list_editable = (
        "hours",
        "description",
        "additional_charges",
        "additional_charges_notes",
    )

    list_filter = (
        "ownership",
        ("house", admin.RelatedOnlyFieldListFilter),
        WorkEntryMonthFilter,
        "house__customer",
        "service",
    )

    def get_list_filter(self, request):
        return self.list_filter

    ordering = (
        "work_date",
        "house__name",
        "pk",
    )

    date_hierarchy = "work_date"

    list_per_page = 200
    list_max_show_all = 1000

    list_select_related = (
        "house",
        "employee",
        "service__department",
    )

    @admin.display(
        description="Service",
        ordering="service__name",
    )
    def compact_service(self, obj):
        return format_html(
            '<div style="width:160px; '
            'white-space:normal; '
            'overflow-wrap:anywhere; '
            'line-height:1.4;">{}</div>',
            obj.service,
        )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)

        if obj:
            return tuple(fields) + (
                "ownership",
                "employee",
                "house",
                "service",
            )

        return fields

    def save_model(self, request, obj, form, change):
        entry = (
            WorkEntry.objects.get(pk=obj.pk)
            if change else WorkEntry()
        )

        fields = (
            "ownership",
            "employee",
            "house",
            "service",
            "work_date",
            "hours",
            "description",
            "additional_charges",
            "additional_charges_notes",
        )

        for field in fields:
            if not change or field in form.changed_data:
                setattr(entry, field, getattr(obj, field))

        if not change:
            entry.ownership = Ownership.CUSTOMER
            obj.ownership = Ownership.CUSTOMER

        entry.save()

        obj.pk = entry.pk
        obj._state.adding = False
        obj._state.db = entry._state.db

        for field in (
            "employee_salary_type_snapshot",
            "employee_rate_snapshot",
            "customer_hourly_rate_snapshot",
            "employee_cost",
            "customer_charge",
            "created_at",
        ):
            setattr(obj, field, getattr(entry, field))

    def delete_model(self, request, obj):
        WorkEntry.objects.get(pk=obj.pk).delete()

    def delete_queryset(self, request, queryset):
        WorkEntry.objects.filter(
            pk__in=queryset.values_list("pk", flat=True)
        ).delete()


from .models import StorageProduct, StorageReceipt, StorageMovement


@admin.register(StorageProduct)
class StorageProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'unit', 'current_stock', 'minimum_stock', 'active')
    list_filter = ('category', 'unit', 'active')
    search_fields = ('name', 'supplier_code', 'brand')
    readonly_fields = ('current_stock',)
    fields = ('name', 'category', 'unit', 'current_stock', 'active')

    def get_readonly_fields(self, request, obj=None):
        if obj and (obj.storagereceipt_set.exists() or obj.storagemovement_set.exists()):
            return ('current_stock', 'unit')
        return self.readonly_fields


class PostedStorageAdmin(admin.ModelAdmin):
    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StorageReceipt)
class StorageReceiptAdmin(PostedStorageAdmin):
    list_display = ('delivery_date', 'product', 'supplier', 'invoice', 'quantity', 'units_per_package', 'net_total')
    list_filter = ('product__category', 'delivery_date', 'supplier', 'opening_stock')
    search_fields = ('product__name', 'product__supplier_code', 'invoice__invoice_number')
    autocomplete_fields = ('product',)


@admin.register(StorageMovement)
class StorageMovementAdmin(PostedStorageAdmin):
    list_display = ('distribution_date', 'product', 'movement_type', 'quantity', 'employee', 'house')
    list_filter = ('product__category', 'movement_type', 'movement_date', 'house', 'employee')
    search_fields = ('product__name', 'product__supplier_code', 'notes')
    autocomplete_fields = ('product',)


    @admin.display(description="Distribution date", ordering="movement_date")
    def distribution_date(self, obj):
        return obj.movement_date or timezone.localtime(obj.created_at).date()



from .models import SpecialProject


class ProjectPurchaseInline(admin.TabularInline):
    model = Invoice
    fk_name = "special_project"
    fields = ("invoice_date", "supplier", "invoice_number", "project_cost_type", "ownership", "amount", "attachment")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(SpecialProject)
class SpecialProjectAdmin(admin.ModelAdmin):
    inlines = (ProjectPurchaseInline,)
    list_display = ('project_number', 'title', 'house', 'customer_name',
                    'billing_method', 'offer_amount', 'hourly_charge', 'status', 'start_date', 'completion_date')
    list_filter = ('status', 'billing_method', 'house__customer__company_name')
    search_fields = ('title', 'house__name', 'house__customer__name', 'description')
    autocomplete_fields = ('house',)
    list_select_related = ('house', 'house__customer')
    readonly_fields = ('project_number', 'customer_name', 'work_type', 'created_at', 'updated_at')
    fieldsets = (
        ('Project information', {'fields': ('project_number', 'house', 'customer_name', 'work_type', 'title', 'description', 'status')}),
        ('Offer (excluding VAT)', {'fields': ('billing_method', 'offer_amount', 'hourly_charge'),
          'description': 'Fixed price: enter offer amount only. Hours and materials: enter hourly charge only. Stage 1 does not post customer charges.'}),
        ('Schedule', {'fields': ('start_date', 'expected_completion_date', 'completion_date')}),
        ('Notes and history', {'fields': ('notes', 'created_at', 'updated_at')}),
    )

    class Media:
        js = ('core/special_project_billing.js',)

    @admin.display(description="Work type")
    def work_type(self, obj):
        return SpecialProject.WORK_TYPE

    @admin.display(description='Customer', ordering='house__customer__name')
    def customer_name(self, obj):
        return obj.house.customer.name if obj and obj.house_id and obj.house.customer_id else '—'

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and obj.status not in (SpecialProject.Status.DRAFT, SpecialProject.Status.SENT):
            return (*fields, 'house', 'billing_method', *(() if obj.billing_method == SpecialProject.BillingMethod.ACTUAL and obj.hourly_charge is None else ('offer_amount', 'hourly_charge')))
        return fields

    def has_delete_permission(self, request, obj=None):
        return False


from .models import ExtraCheck


class ExtraCheckWorkInline(admin.TabularInline):
    model = WorkEntry
    fk_name = "extra_check"
    fields = ("employee", "work_date", "hours", "description", "employee_cost")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ExtraCheck)
class ExtraCheckAdmin(admin.ModelAdmin):
    list_display = ("check_date", "customer_name", "house", "title", "flat_fee", "employee_count", "total_hours")
    list_filter = ("check_date", "house__customer__company_name", "house")
    search_fields = ("title", "description", "house__name", "house__customer__name")
    autocomplete_fields = ("house",)
    list_select_related = ("house", "house__customer")
    date_hierarchy = "check_date"
    readonly_fields = ("customer_name", "created_at", "employee_count", "total_hours")
    fieldsets = (
        ("Check information", {"fields": ("house", "customer_name", "check_date", "title", "description")}),
        ("Customer charge", {"fields": ("flat_fee",), "description": "One flat fee for the entire check. Zero is allowed."}),
        ("Work history", {"fields": ("employee_count", "total_hours", "created_at")}),
    )
    inlines = (ExtraCheckWorkInline,)

    def get_queryset(self, request):
        from django.db.models import Count
        return super().get_queryset(request).annotate(
            check_employee_count=Count("work_entries__employee", distinct=True),
            check_total_hours=Sum("work_entries__hours"),
        )

    @admin.display(description="Customer", ordering="house__customer__name")
    def customer_name(self, obj):
        return obj.house.customer.name if obj and obj.house_id and obj.house.customer_id else "—"

    @admin.display(description="Employees", ordering="check_employee_count")
    def employee_count(self, obj):
        return getattr(obj, "check_employee_count", 0)

    @admin.display(description="Total hours", ordering="check_total_hours")
    def total_hours(self, obj):
        return getattr(obj, "check_total_hours", None) or Decimal("0.00")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and obj.work_entries.exists():
            return (*fields, "house")
        return fields

    def has_delete_permission(self, request, obj=None):
        # Django's standard confirmation lists cascaded work entries and checks permissions.
        return super().has_delete_permission(request, obj)


@admin.register(EmployeeGroup)
class EmployeeGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "member_count")
    list_filter = ("is_active",)
    search_fields = ("name",)
    filter_horizontal = ("employees",)
    fields = ("name", "is_active", "employees")

    @admin.display(description="Employees")
    def member_count(self, obj):
        return obj.employees.count()


@admin.register(EmployeeAttendance)
class EmployeeAttendanceAdmin(admin.ModelAdmin):
    list_display = ("date", "employee", "salary_type", "status", "hours", "updated_at")
    list_filter = ("date", "salary_type", "status", "employee__department")
    search_fields = ("employee__first_name", "employee__last_name", "notes")
    autocomplete_fields = ("employee",)
    list_select_related = ("employee", "employee__department")
    date_hierarchy = "date"
    ordering = ("-date", "employee__last_name", "employee__first_name")
    fields = ("employee", "date", "salary_type", "status", "hours", "notes", "updated_at")
    readonly_fields = ("salary_type", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "employee", "date") if obj else fields

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "hours" in form.base_fields:
            form.base_fields["hours"].help_text = (
                "Hourly employees: enter actual hours for present days (up to 24). "
                "Leave blank for salaried employees and non-working days."
            )
        return form


# ==================================================
# VILLA GROUPS / SHARED EXPENSE TEMPLATES
# ==================================================

from .models import (
    VillaGroup,
    VillaGroupMember,
    VillaGroupPlot,
    VILLA_GROUP_SHARE_TOTAL,
)


def _format_villa_group_share(value):
    formatted = format(value, "f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


class VillaGroupMemberInlineFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if self.instance.allocation_method != VillaGroup.AllocationMethod.BY_PLOT:
            return
        if any(
            form.cleaned_data.get("house") and not form.cleaned_data.get("DELETE")
            for form in self.forms
            if form.cleaned_data
        ):
            raise ValidationError(
                "For a complex using plot shares, add the villas to its individual "
                "land plots, not directly to the complex."
            )


class VillaGroupPlotInlineFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if self.instance.kind == VillaGroup.Kind.COMPLEX:
            return
        if any(
            form.cleaned_data.get("plot_group") and not form.cleaned_data.get("DELETE")
            for form in self.forms
            if form.cleaned_data
        ):
            raise ValidationError("Only a whole complex may contain linked land plots.")


class VillaGroupMemberInline(admin.TabularInline):
    model = VillaGroupMember
    fk_name = "group"
    formset = VillaGroupMemberInlineFormSet
    extra = 1
    autocomplete_fields = ("house",)
    fields = ("house", "customer_name", "ownership_share", "ownership_percentage")
    readonly_fields = ("customer_name", "ownership_percentage")
    verbose_name = "Villa and ownership share"
    verbose_name_plural = "Villas and ownership shares (χιλιοστά)"
    show_change_link = False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("house", "house__customer")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "house":
            kwargs["queryset"] = House.objects.filter(
                is_company_property=False, customer__isnull=False
            ).order_by("name", "pk")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description="Customer")
    def customer_name(self, obj):
        if obj and obj.house_id and obj.house.customer_id:
            return obj.house.customer.name
        return "—"

    @admin.display(description="Percentage")
    def ownership_percentage(self, obj):
        if not obj or obj.ownership_share is None:
            return "—"
        return f"{_format_villa_group_share(obj.ownership_share / Decimal('10'))}%"


class VillaGroupPlotInline(admin.TabularInline):
    model = VillaGroupPlot
    fk_name = "complex_group"
    formset = VillaGroupPlotInlineFormSet
    extra = 1
    autocomplete_fields = ("plot_group",)
    fields = ("plot_group", "ownership_share", "ownership_percentage")
    readonly_fields = ("ownership_percentage",)
    verbose_name = "Linked land plot"
    verbose_name_plural = "Linked land plots — whole complexes only"
    show_change_link = False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("plot_group")

    @admin.display(description="Percentage of complex")
    def ownership_percentage(self, obj):
        if not obj or obj.ownership_share is None:
            return "—"
        return f"{_format_villa_group_share(obj.ownership_share / Decimal('10'))}%"


@admin.register(VillaGroup)
class VillaGroupAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "kind",
        "allocation_method",
        "villa_count",
        "plot_count",
        "share_total",
        "shares_ready",
        "is_active",
    )
    list_filter = ("kind", "allocation_method", "is_active")
    search_fields = (
        "name",
        "notes",
        "members__house__name",
        "members__house__customer__name",
        "plot_links__plot_group__name",
        "plot_links__plot_group__members__house__name",
        "plot_links__plot_group__members__house__customer__name",
    )
    ordering = ("name",)
    list_per_page = 25
    inlines = (VillaGroupMemberInline, VillaGroupPlotInline)
    readonly_fields = ("villa_count", "plot_count", "share_total", "allocation_status", "created_at")
    fieldsets = (
        (
            "Group information",
            {
                "fields": ("name", "kind", "allocation_method", "is_active", "notes"),
                "description": (
                    "Create land plots before creating a whole complex. Enter villa shares "
                    "out of 1000 for each plot. A complex can use separate complex-wide villa "
                    "shares, or the plot shares followed by the villa shares within each plot. "
                    "You may save drafts while you collect the correct ownership shares."
                ),
            },
        ),
        (
            "Allocation overview",
            {
                "fields": ("villa_count", "plot_count", "share_total", "allocation_status", "created_at"),
                "description": (
                    "Totals and validation below reflect the last saved membership. "
                    "A valid template does not post an invoice or charge a customer."
                ),
            },
        ),
    )

    def get_inlines(self, request, obj=None):
        # Both sets are available on creation because the group type is not saved yet.
        # On subsequent edits, hide sections that are not applicable.
        if obj is None:
            return (VillaGroupMemberInline, VillaGroupPlotInline)
        if obj.kind != VillaGroup.Kind.COMPLEX:
            return (VillaGroupMemberInline,)
        if obj.allocation_method == VillaGroup.AllocationMethod.BY_PLOT:
            return (VillaGroupPlotInline,)
        return (VillaGroupMemberInline, VillaGroupPlotInline)

    @admin.display(description="Villas")
    def villa_count(self, obj):
        return obj.get_houses().count() if obj and obj.pk else 0

    @admin.display(description="Plots")
    def plot_count(self, obj):
        return obj.plot_links.count() if obj and obj.pk else 0

    @admin.display(description="Ownership total")
    def share_total(self, obj):
        if not obj or not obj.pk:
            return "—"
        rows = (
            obj.plot_links
            if obj.allocation_method == VillaGroup.AllocationMethod.BY_PLOT
            else obj.members
        )
        result = rows.aggregate(
            total=Sum("ownership_share"),
            entries=models.Count("pk"),
            known=models.Count("ownership_share"),
        )
        if not result["entries"]:
            return "No shares entered"
        total = result["total"] or Decimal("0")
        missing = result["entries"] - result["known"]
        label = f"{_format_villa_group_share(total)} / {_format_villa_group_share(VILLA_GROUP_SHARE_TOTAL)}"
        return f"{label} ‰ ({missing} missing)" if missing else f"{label} ‰"

    @admin.display(description="Shares ready", boolean=True)
    def shares_ready(self, obj):
        if not obj or not obj.pk or not obj.is_active:
            return False
        try:
            obj.get_ownership_weights()
        except ValidationError:
            return False
        return True

    @admin.display(description="Allocation status")
    def allocation_status(self, obj):
        if not obj or not obj.pk:
            return "Save the group to validate its ownership shares."
        if not obj.is_active:
            return "Inactive — not available for new shared charges."
        try:
            obj.get_ownership_weights()
        except ValidationError as exc:
            return "Incomplete — " + "; ".join(exc.messages)
        return "Ready — ownership shares total 1000‰."

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        group = form.instance
        if group.is_active:
            try:
                group.get_ownership_weights()
            except ValidationError as exc:
                self.message_user(
                    request,
                    "Group saved as an incomplete allocation template: " + "; ".join(exc.messages),
                    level=messages.WARNING,
                )
