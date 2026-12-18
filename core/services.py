from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum, Min, Q, OuterRef, Subquery
from django.utils import timezone
from .material_billing import material_total, customer_movements

from .models import (
    House,
    Ownership,
    IKA, IkaGift,
    Company_Gas,
    DepartmentCost,
    Department,
    WorkEntry,
    ExtraCheck,
    Invoice,
    VillaProgram,
    VillaFinancialSummary,
    DepartmentFinancialSummary,
)


ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def money(value):
    return Decimal(value or ZERO).quantize(
        CENT,
        rounding=ROUND_HALF_UP,
    )


# --------------------------------------------------
# SHARED VILLA CHARGES
# --------------------------------------------------

from fractions import Fraction
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import VillaGroup, VillaSharedCharge, VillaSharedAllocation, VillaSharedWorkSource


def _shared_split_cents(amount, weights):
    """Exact largest-remainder split. Zero is reserved as the overhead bucket."""
    if amount < ZERO or money(amount) != amount:
        raise ValidationError("Enter a non-negative amount in whole cents.")
    fractions = {key: Fraction(weight) for key, weight in weights.items()}
    if not fractions or any(value < 0 for value in fractions.values()):
        raise ValidationError("Use non-negative allocation shares.")
    total = sum(fractions.values(), Fraction(0))
    if total <= 0:
        raise ValidationError("The allocation basis must have a positive total.")
    cents = int(amount * 100)
    exact = {key: cents * weight / total for key, weight in fractions.items()}
    rounded = {key: value.numerator // value.denominator for key, value in exact.items()}
    order = sorted(exact, key=lambda key: (-(exact[key] - rounded[key]), key))
    for key in order[:cents - sum(rounded.values())]:
        rounded[key] += 1
    return {key: money(Decimal(value) / 100) for key, value in rounded.items()}


def _fraction_money(value):
    """Round a Fraction to cents, half up, without intermediate rounding."""
    cents = abs(value * 100)
    rounded = (2 * cents.numerator + cents.denominator) // (2 * cents.denominator)
    return money(Decimal(-rounded if value < 0 else rounded) / 100)


def calculate_shared_villa_distribution(group, house_ids, amount, *,
                                       method="ownership", excluded_policy="", custom_shares=None):
    """Recompute the allocation on the server; do not trust browser charge amounts."""
    if not group.pk or not group.is_active:
        raise ValidationError("Select an active villa group.")
    amount = Decimal(amount)
    if not amount.is_finite() or amount < ZERO or money(amount) != amount or amount >= Decimal("10000000000"):
        raise ValidationError("Enter a valid non-negative charge with at most two decimal places.")
    group_ids = set(group.get_houses().values_list("pk", flat=True))
    provided = list(group_ids if house_ids is None else house_ids)
    selected_ids = set(provided)
    if not selected_ids or len(selected_ids) > 500 or len(provided) != len(selected_ids):
        raise ValidationError("Select between one and 500 distinct villas.")
    if House.objects.filter(pk__in=selected_ids, customer__isnull=False,
                            is_company_property=False).count() != len(selected_ids):
        raise ValidationError("Select valid customer villas.")
    if method not in VillaSharedCharge.Method.values:
        raise ValidationError("Select a valid allocation method.")
    if excluded_policy and (method != "ownership" or excluded_policy not in ("retain", "redistribute")):
        raise ValidationError("Select a valid excluded-villa policy.")
    if method != "custom" and custom_shares is not None:
        raise ValidationError("Custom shares require custom allocation.")
    unallocated = ZERO
    if method == "ownership":
        if selected_ids - group_ids:
            raise ValidationError("Use equal or custom allocation when adding villas outside the group.")
        original = group.get_ownership_weights()
        if set(original) != group_ids:
            raise ValidationError("Group membership changed. Refresh and try again.")
        if group_ids - selected_ids and not excluded_policy:
            raise ValidationError("Choose whether excluded shares are retained or redistributed.")
        weights = {pk: original[pk] for pk in selected_ids}
        if excluded_policy == "retain":
            basis = sum(original.values(), Decimal("0"))
            full = _shared_split_cents(amount, original)
            amounts = {pk: full[pk] for pk in selected_ids}
            unallocated = amount - sum(amounts.values(), ZERO)
        else:
            basis = sum(weights.values(), Decimal("0"))
            amounts = _shared_split_cents(amount, weights)
    elif method == "equal":
        weights = {pk: Decimal("1") for pk in selected_ids}
        basis = sum(weights.values(), Decimal("0"))
        amounts = _shared_split_cents(amount, weights)
    else:
        if custom_shares is None or set(custom_shares) != selected_ids:
            raise ValidationError("Enter exactly one custom share for every selected villa.")
        weights = {pk: Decimal(share) for pk, share in custom_shares.items()}
        for weight in weights.values():
            if (not weight.is_finite() or not ZERO <= weight <= Decimal("1000")
                    or weight.quantize(Decimal("0.001")) != weight):
                raise ValidationError("Enter ownership shares between zero and 1000, with at most three decimals.")
        basis = sum(weights.values(), Decimal("0"))
        if basis != Decimal("1000"):
            raise ValidationError("Custom shares must total 1000.")
        amounts = _shared_split_cents(amount, weights)
    return {"amounts": amounts, "weights": weights, "basis": basis, "unallocated": unallocated}


@transaction.atomic
def post_villa_shared_charge(*, group, house_ids, amount, method="ownership", excluded_policy="",
                            custom_shares=None, invoice=None, work_entries=None, description=""):
    """Internal posting primitive. Call with source creation and refresh scheduling in
    the same outer transaction. No public endpoint is enabled by this function.
    """
    group = VillaGroup.objects.select_for_update().get(pk=group.pk)
    # Lock linked plot templates too; admin edits save their parent record first.
    list(VillaGroup.objects.select_for_update().filter(
        pk__in=group.plot_links.values_list("plot_group_id", flat=True)
    ).order_by("pk"))
    work_entries = list(work_entries or [])
    if bool(invoice) == bool(work_entries):
        raise ValidationError("Supply one original invoice or a set of original work entries.")
    distribution = calculate_shared_villa_distribution(
        group, house_ids, amount, method=method, excluded_policy=excluded_policy, custom_shares=custom_shares
    )
    selected_ids = set(distribution["amounts"])
    houses = {house.pk: house for house in House.objects.select_for_update().filter(pk__in=selected_ids).order_by("pk")}
    if len(houses) != len(selected_ids) or any(
        h.is_company_property or not h.customer_id for h in houses.values()
    ):
        raise ValidationError("A villa changed. Refresh and try again.")

    if invoice:
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if VillaSharedCharge.objects.filter(invoice=invoice).exists():
            raise ValidationError("This supplier invoice already belongs to a shared charge.")
        if (invoice.ownership != Ownership.COMPANY or invoice.house_id or invoice.special_project_id
                or invoice.amount != Decimal(amount)):
            raise ValidationError("The original supplier invoice must be unassigned and match the total amount.")
        kind = VillaSharedCharge.Kind.INVOICE
        department_id, day = invoice.department_id, invoice.invoice_date
        wages = ZERO
        description = description or invoice.description
        sources = []
    else:
        source_ids = [entry.pk for entry in work_entries]
        if None in source_ids or len(source_ids) != len(set(source_ids)):
            raise ValidationError("Select distinct saved employee work entries.")
        sources = list(WorkEntry.objects.select_for_update().filter(pk__in=source_ids).order_by("pk"))
        if len(sources) != len(source_ids) or VillaSharedWorkSource.objects.filter(work_entry_id__in=source_ids).exists():
            raise ValidationError("A work entry is missing or already shared.")
        first = sources[0]
        if len({entry.employee_id for entry in sources}) != len(sources):
            raise ValidationError("Record each employee only once per shared job.")
        if any(entry.ownership != Ownership.COMPANY or entry.house_id or entry.special_project_id
               or entry.extra_check_id or entry.is_special or entry.work_date != first.work_date
               or entry.service_id != first.service_id for entry in sources):
            raise ValidationError("Use ordinary unassigned work for the same date and service.")
        kind = VillaSharedCharge.Kind.WORK
        department_id, day = first.service.department_id, first.work_date
        wages = sum((entry.employee_cost for entry in sources), ZERO)
        description = description or first.description

    weights = distribution["weights"]
    basis = distribution["basis"]
    cost_weights = dict(weights)
    remainder = basis - sum(weights.values(), Decimal("0"))
    if remainder:
        cost_weights[0] = remainder
    cost_allocations = _shared_split_cents(money(wages), cost_weights)
    charge = VillaSharedCharge.objects.create(
        group=group, group_name_snapshot=group.name, kind=kind, method=method,
        excluded_policy=excluded_policy, department_id=department_id, charge_date=day,
        invoice=invoice, description=description, total_amount=amount,
        unallocated_amount=distribution["unallocated"], basis_total=basis,
    )
    for entry in sources:
        VillaSharedWorkSource.objects.create(charge=charge, work_entry=entry)
    for pk in sorted(selected_ids):
        VillaSharedAllocation.objects.create(
            charge=charge, house=houses[pk], customer_id=houses[pk].customer_id,
            amount=distribution["amounts"][pk], basis_weight=weights[pk],
            employee_cost=cost_allocations[pk],
        )
    charge.posted_at = timezone.now()
    charge.save(update_fields=["posted_at"])
    return charge


def shared_villa_allocations(*, house_ids=None, customer_id=None, start=None, end=None,
                            department=None):
    """Posted customer-ledger lines; use the frozen billed customer, not today's owner."""
    qs = VillaSharedAllocation.objects.filter(charge__posted_at__isnull=False)
    if house_ids is not None:
        qs = qs.filter(house_id__in=house_ids)
    if customer_id is not None:
        qs = qs.filter(customer_id=customer_id)
    if start is not None:
        qs = qs.filter(charge__charge_date__gte=start)
    if end is not None:
        qs = qs.filter(charge__charge_date__lte=end)
    if department is not None:
        qs = qs.filter(charge__department=department)
    return qs


def shared_villa_totals(house_ids=None, start=None, end=None, *, department=None):
    qs = shared_villa_allocations(house_ids=house_ids, start=start, end=end, department=department)
    result = qs.aggregate(
        work_revenue=Sum("amount", filter=Q(charge__kind="work")),
        invoice_expenses=Sum("amount", filter=Q(charge__kind="invoice")),
        employee_cost=Sum("employee_cost"),
    )
    return {key: money(value) for key, value in result.items()}


def shared_unallocated_invoice_cost(start, end, *, department=None):
    qs = VillaSharedCharge.objects.filter(
        kind=VillaSharedCharge.Kind.INVOICE, posted_at__isnull=False, charge_date__range=(start, end)
    )
    if department is not None:
        qs = qs.filter(department=department)
    return money(qs.aggregate(total=Sum("unallocated_amount"))["total"])


def extra_check_total(house_ids=None, start=None, end=None, *, department=None):
    """Count each visit fee once; attribute to the first linked work entry's department."""
    checks = ExtraCheck.objects.filter(house__is_company_property=False, house__customer__isnull=False)
    if house_ids is not None:
        checks = checks.filter(house_id__in=house_ids)
    if start is not None:
        checks = checks.filter(check_date__gte=start)
    if end is not None:
        checks = checks.filter(check_date__lte=end)
    if department is not None:
        first_entry = WorkEntry.objects.filter(extra_check_id=OuterRef("pk")).order_by("pk")
        checks = checks.annotate(fee_department=Subquery(first_entry.values("service__department_id")[:1])).filter(fee_department=department.pk)
    return money(checks.aggregate(total=Sum("flat_fee"))["total"])


# --------------------------------------------------
# VILLA PROGRAM REVENUE
# --------------------------------------------------

def get_monthly_program_revenue(house, period_start):
    """
    Calculate monthly revenue for all active villa programs.

    All villa program types use monthly prices.
    A full monthly price is charged if the program overlaps
    any part of the calendar month. No prorating.

    Blank start date = villa creation date (provisional). Future months are excluded.
    Blank end date = no upper date boundary.
    """

    period_start, period_end = get_month_dates(
        period_start.year,
        period_start.month,
    )

    if house.is_company_property or period_start > timezone.localdate():
        return ZERO

    programs = VillaProgram.objects.filter(house=house)

    total_revenue = ZERO

    for program in programs:
        if (
            ((program.start_date or timezone.localdate(house.created_at)) <= min(period_end, timezone.localdate()))
            and
            (program.end_date is None or program.end_date >= period_start)
        ):
            total_revenue += money(program.price)

    return money(total_revenue)


def get_yearly_program_revenue(house, year):
    """Add program revenue for all 12 calendar months."""

    total_revenue = ZERO

    for month in range(1, 13):
        month_start = date(year, month, 1)

        total_revenue += get_monthly_program_revenue(
            house,
            month_start,
        )

    return money(total_revenue)


# --------------------------------------------------
# DATE HELPERS
# --------------------------------------------------

def get_month_dates(year, month):
    period_start = date(year, month, 1)
    last_day = monthrange(year, month)[1]
    period_end = date(year, month, last_day)

    return period_start, period_end


def get_next_month(period_start):
    if period_start.month == 12:
        return date(period_start.year + 1, 1, 1)

    return date(
        period_start.year,
        period_start.month + 1,
        1,
    )


def aggregate_amounts(queryset, fields):
    result = queryset.aggregate(
        **{field: Sum(field) for field in fields}
    )

    return {
        field: money(result[field])
        for field in fields
    }


# --------------------------------------------------
# VILLA MONTHLY SUMMARY
# --------------------------------------------------

def monthly_employee_expenses(year, month):
    """Return allocations by (house_id, department_id); None house = overhead.

    Allocate each employee's monthly IKA and fuel by recorded hours. Round
    cumulative shares so the allocated cents always equal the original cost.
    """
    start, end = get_month_dates(year, month)
    if start > timezone.localdate():
        return {}
    end = min(end, timezone.localdate())
    costs = {}
    for model in (IKA, IkaGift):
        for row in model.objects.filter(period=start).select_related("employee"):
            key = (row.employee_id, row.employee.department_id)
            costs.setdefault(key, [ZERO, ZERO])[0] += row.amount
    for row in Company_Gas.objects.filter(date__range=(start, end)).select_related("employee"):
        key = (row.employee_id, row.employee.department_id)
        costs.setdefault(key, [ZERO, ZERO])[1] += row.price_total
    allocations = {}
    for (employee_id, department_id), amounts in costs.items():
        entries = WorkEntry.objects.filter(employee_id=employee_id, work_date__range=(start, end), hours__gt=0)
        groups = list(entries.filter(shared_villa_source__charge__posted_at__isnull=True).values("house_id", "service__department_id").annotate(weight=Sum("hours")).order_by("house_id", "service__department_id"))
        shared_entries = list(entries.filter(shared_villa_source__charge__posted_at__isnull=False)
                              .select_related("shared_villa_source__charge", "service")
                              .prefetch_related("shared_villa_source__charge__allocations"))
        if shared_entries:
            weights = {(g["house_id"], g["service__department_id"]): Fraction(g["weight"]) for g in groups}
            for entry in shared_entries:
                charge = entry.shared_villa_source.charge
                hours = Fraction(entry.hours)
                used = Fraction(0)
                for allocation in charge.allocations.all():
                    weight = hours * Fraction(allocation.basis_weight) / Fraction(charge.basis_total)
                    key = (allocation.house_id, entry.service.department_id)
                    weights[key] = weights.get(key, Fraction(0)) + weight
                    used += weight
                if used < hours:
                    key = (None, entry.service.department_id)
                    weights[key] = weights.get(key, Fraction(0)) + hours - used
            groups = [{"house_id": h, "service__department_id": d, "weight": weight}
                      for (h, d), weight in sorted(weights.items(), key=lambda item: (item[0][0] is None, item[0][0] or 0, item[0][1] or 0))
                      if weight > 0]
        if not groups:
            groups = [{"house_id": None, "service__department_id": department_id, "weight": Decimal(1)}]
        total = sum(g["weight"] for g in groups)
        cumulative = Fraction(0) if shared_entries else ZERO
        previous = [ZERO, ZERO]
        for g in groups:
            cumulative += g["weight"]
            key = (g["house_id"], g["service__department_id"] or department_id)
            bucket = allocations.setdefault(key, [ZERO, ZERO])
            for i, amount in enumerate(amounts):
                current = (_fraction_money(Fraction(amount) * cumulative / total)
                           if shared_entries else money(amount * cumulative / total))
                bucket[i] += current - previous[i]
                previous[i] = current
    return allocations


def allocated_employee_expenses(year, month, house=None, department=None, allocations=None):
    if allocations is None:
        allocations = monthly_employee_expenses(year, month)
    values = [v for (h, d), v in allocations.items()
              if (house is None or h == house.pk) and (department is None or d == department.pk)]
    return tuple(money(sum((v[i] for v in values), ZERO)) for i in range(2))


def company_invoice_queryset(queryset):
    return queryset.filter(ownership=Ownership.COMPANY, villa_shared_charge__posted_at__isnull=True)


def get_company_monthly_costs(year, month):
    """Direct company totals, including overhead with no recorded work hours.

    Do not add these totals again to allocated villa/department costs.
    """
    start, end = get_month_dates(year, month)
    end = min(end, timezone.localdate())
    ika, gas = allocated_employee_expenses(year, month)
    wages = money(WorkEntry.objects.filter(work_date__range=(start, end)).aggregate(v=Sum("employee_cost"))["v"])
    invoices = money(company_invoice_queryset(Invoice.objects.filter(invoice_date__range=(start, end))).aggregate(v=Sum("amount"))["v"]) + shared_unallocated_invoice_cost(start, end)
    other = money(DepartmentCost.objects.filter(cost_date__range=(start, end)).aggregate(v=Sum("amount"))["v"])
    return {"employee_cost": wages, "ika_cost": ika, "gas_cost": gas, "company_invoice_cost": invoices, "other_department_cost": other, "total_cost": money(wages + ika + gas + invoices + other)}


PROGRAM_DEPARTMENTS = {
    "basic property management": "bp",
    "garden maintenance (monthly)": "gardening",
    "pool maintenance (monthly)": "pool",
    "desalination services": "desalination",
    "υπηρεσίες αφαλάτωσης": "desalination",
}


def department_program_revenue(department, start, end, house=None):
    kind = PROGRAM_DEPARTMENTS.get(department.name.strip().lower())
    if not kind or end < start:
        return ZERO
    # Do not duplicate program revenue across aliases of the same program type.
    matching = [d.pk for d in Department.objects.all()
                if PROGRAM_DEPARTMENTS.get(d.name.strip().lower()) == kind]
    if department.pk != min(matching):
        return ZERO
    programs = VillaProgram.objects.filter(program_type=kind,
        house__is_company_property=False, house__customer__isnull=False).select_related("house")
    if house is not None:
        programs = programs.filter(house=house)
    return money(sum((p.price for p in programs
        if (p.start_date or timezone.localdate(p.house.created_at)) <= end
        and (p.end_date is None or p.end_date >= start)), ZERO))


def refresh_villa_month(house, year, month, *, allocations=None):
    period_start, period_end = get_month_dates(
        year,
        month,
    )
    period_end = min(period_end, timezone.localdate())

    work = WorkEntry.objects.filter(
        ownership=Ownership.CUSTOMER,
        house=house,
        work_date__range=(period_start, period_end),
    ).aggregate(
        revenue=Sum("customer_charge"),
        employee_cost=Sum("employee_cost"),
    )

    invoices = Invoice.objects.filter(
        ownership=Ownership.CUSTOMER,
        house=house,
        invoice_date__range=(period_start, period_end),
    ).aggregate(
        expenses=Sum("amount"),
    )

    shared = shared_villa_totals([house.pk], period_start, period_end)
    work_revenue = money(work["revenue"]) + extra_check_total([house.pk], period_start, period_end) + shared["work_revenue"]
    employee_cost = money(work["employee_cost"]) + shared["employee_cost"]
    invoice_expenses = money(invoices["expenses"]) + shared["invoice_expenses"]

    ika_cost, gas_cost = allocated_employee_expenses(year, month, house=house, allocations=allocations)
    company_invoice_cost = ZERO  # Company invoices have no villa.

    program_revenue = get_monthly_program_revenue(
        house,
        period_start,
    )

    material_revenue = material_total([house.pk], period_start, min(period_end, timezone.localdate()))

    material_purchase_cost = sum((money(m.quantity * m.purchase_unit_cost)
        for m in customer_movements([house.pk], period_start, min(period_end, timezone.localdate()))
        if m.purchase_unit_cost is not None), ZERO)
    other_department_cost = money(DepartmentCost.objects.filter(house=house,
        cost_date__range=(period_start, min(period_end, timezone.localdate()))).aggregate(v=Sum("amount"))["v"])
    # Villa attribution only: company totals retain the original purchase invoices.
    total_revenue = money(
        work_revenue + program_revenue + material_revenue
    )

    # Total cost includes wages, allocated IKA/fuel and company invoice costs.
    total_cost = money(
        employee_cost + ika_cost + gas_cost + company_invoice_cost + material_purchase_cost + other_department_cost
    )

    # Gross margin is revenue minus all costs.
    gross_margin = money(
        total_revenue - total_cost
    )

    summary, created = VillaFinancialSummary.objects.update_or_create(
        house=house,
        period_type="monthly",
        period_start=period_start,
        defaults={
            "work_revenue": work_revenue,
            "program_revenue": program_revenue,
            "material_revenue": material_revenue,
            "material_purchase_cost": material_purchase_cost,
            "other_department_cost": other_department_cost,
            "total_revenue": total_revenue,
            "employee_cost": employee_cost,
            "invoice_expenses": invoice_expenses,
            "ika_cost": ika_cost,
            "gas_cost": gas_cost,
            "company_invoice_cost": company_invoice_cost,
            "total_cost": total_cost,
            "gross_margin": gross_margin,
        },
    )

    return summary


# --------------------------------------------------
# VILLA YEARLY SUMMARY
# --------------------------------------------------

def refresh_villa_year(house, year, *, rebuild=True):
    # Refresh every month first, so the yearly figures
    # are calculated from the latest monthly data.
    existing = set(VillaFinancialSummary.objects.filter(house=house, period_type="monthly", period_start__year=year).values_list("period_start__month", flat=True))
    for month in range(1, 13):
        if not rebuild and month in existing:
            continue
        refresh_villa_month(
            house,
            year,
            month,
        )

    monthly_records = VillaFinancialSummary.objects.filter(
        house=house,
        period_type="monthly",
        period_start__year=year,
    )

    totals = aggregate_amounts(
        monthly_records,
        [
            "work_revenue",
            "program_revenue",
            "material_revenue",
            "material_purchase_cost",
            "other_department_cost",
            "employee_cost",
            "invoice_expenses",
            "ika_cost",
            "gas_cost",
            "company_invoice_cost",
        ],
    )

    # Yearly revenue includes work, programs and material sales.
    total_revenue = money(
        totals["work_revenue"] + totals["program_revenue"] + totals["material_revenue"]
    )

    # Yearly cost includes wages, allocated IKA/fuel and company invoice costs.
    total_cost = money(
        totals["employee_cost"] + totals["ika_cost"] + totals["gas_cost"] + totals["company_invoice_cost"] + totals["material_purchase_cost"] + totals["other_department_cost"]
    )

    # Gross margin is revenue minus all costs.
    gross_margin = money(
        total_revenue - total_cost
    )

    summary, created = VillaFinancialSummary.objects.update_or_create(
        house=house,
        period_type="yearly",
        period_start=date(year, 1, 1),
        defaults={
            **totals,
            "total_revenue": total_revenue,
            "total_cost": total_cost,
            "gross_margin": gross_margin,
        },
    )

    return summary


# --------------------------------------------------
# REBUILD ALL VILLA SUMMARIES
# --------------------------------------------------

def rebuild_villa_financial_summaries(house):
    today = timezone.localdate()

    first_month = timezone.localdate(
        house.created_at
    ).replace(day=1)

    # Include earlier program start dates if applicable.
    earliest_program_start = VillaProgram.objects.filter(
        house=house,
        start_date__isnull=False,
    ).aggregate(
        first_date=Min("start_date"),
    )["first_date"]

    if earliest_program_start:
        program_first_month = earliest_program_start.replace(day=1)

        if program_first_month < first_month:
            first_month = program_first_month

    # Include historical stock distributions, including legacy movement dates.
    for movement in customer_movements([house.pk]):
        movement_day = movement.movement_date or timezone.localtime(movement.created_at).date()
        first_month = min(first_month, movement_day.replace(day=1))

    for model, field in ((WorkEntry, "work_date"), (Invoice, "invoice_date"), (DepartmentCost, "cost_date"), (ExtraCheck, "check_date")):
        earliest = model.objects.filter(house=house).aggregate(v=Min(field))["v"]
        if earliest:
            first_month = min(first_month, earliest.replace(day=1))
    earliest_shared = shared_villa_allocations(house_ids=[house.pk]).aggregate(v=Min("charge__charge_date"))["v"]
    if earliest_shared:
        first_month = min(first_month, earliest_shared.replace(day=1))
    current_month = first_month
    years = set()

    while current_month <= today.replace(day=1):
        refresh_villa_month(
            house,
            current_month.year,
            current_month.month,
        )

        years.add(current_month.year)

        current_month = get_next_month(current_month)

    # Recalculate yearly summaries after monthly summaries.
    for year in sorted(years):
        refresh_villa_year(
            house,
            year,
        )


# --------------------------------------------------
# DEPARTMENT MONTHLY SUMMARY
# --------------------------------------------------

def refresh_department_month(
    department,
    year,
    month,
    house=None,
    *, allocations=None,
):
    period_start, period_end = get_month_dates(
        year,
        month,
    )
    period_end = min(period_end, timezone.localdate())

    work_queryset = WorkEntry.objects.filter(
        service__department=department,
        work_date__range=(period_start, period_end),
    )

    invoice_queryset = Invoice.objects.filter(
        department=department,
        invoice_date__range=(period_start, period_end),
    )

    if house is not None:
        work_queryset = work_queryset.filter(
            house=house,
        )

        invoice_queryset = invoice_queryset.filter(
            house=house,
        )

    work = work_queryset.aggregate(
        revenue=Sum("customer_charge"),
        employee_cost=Sum("employee_cost"),
    )

    invoices = invoice_queryset.aggregate(
        expenses=Sum("amount"),
    )

    shared = shared_villa_totals([house.pk] if house is not None else None, period_start, period_end, department=department)
    work_revenue = money(work["revenue"]) + extra_check_total([house.pk] if house is not None else None, period_start, period_end, department=department) + shared["work_revenue"]
    employee_cost = money(work["employee_cost"])
    invoice_expenses = money(invoices["expenses"])
    if house is not None:
        employee_cost += shared["employee_cost"]
        invoice_expenses += shared["invoice_expenses"]
    # Department-wide wage and invoice totals already contain each original source once.

    # Customer invoices are reimbursements; only company invoices
    # contribute to operating costs.
    program_revenue = department_program_revenue(department, period_start, min(period_end, timezone.localdate()), house)
    other_qs = DepartmentCost.objects.filter(department=department, cost_date__range=(period_start, min(period_end, timezone.localdate())))
    if house is not None:
        other_qs = other_qs.filter(house=house)
    other_department_cost = money(other_qs.aggregate(v=Sum("amount"))["v"])
    total_revenue = work_revenue + program_revenue
    ika_cost, gas_cost = allocated_employee_expenses(year, month, house=house, department=department, allocations=allocations)
    company_invoice_cost = money(company_invoice_queryset(invoice_queryset).aggregate(v=Sum("amount"))["v"])
    if house is None:
        company_invoice_cost += shared_unallocated_invoice_cost(period_start, period_end, department=department)
    total_cost = employee_cost + ika_cost + gas_cost + company_invoice_cost + other_department_cost
    gross_margin = money(total_revenue - total_cost)

    summary, created = DepartmentFinancialSummary.objects.update_or_create(
        department=department,
        house=house,
        period_type="monthly",
        period_start=period_start,
        defaults={
            "work_revenue": work_revenue,
            "program_revenue": program_revenue,
            "other_department_cost": other_department_cost,
            "employee_cost": employee_cost,
            "invoice_expenses": invoice_expenses,
            "ika_cost": ika_cost,
            "gas_cost": gas_cost,
            "company_invoice_cost": company_invoice_cost,
            "total_revenue": total_revenue,
            "total_cost": total_cost,
            "gross_margin": gross_margin,
        },
    )

    return summary


# --------------------------------------------------
# DEPARTMENT YEARLY SUMMARY
# --------------------------------------------------

def refresh_department_year(
    department,
    year,
    house=None,
    *, rebuild=True,
):
    existing = set(DepartmentFinancialSummary.objects.filter(department=department, house=house, period_type="monthly", period_start__year=year).values_list("period_start__month", flat=True))
    for month in range(1, 13):
        if rebuild or month not in existing:
            refresh_department_month(department, year, month, house=house)
    monthly_records = DepartmentFinancialSummary.objects.filter(
        department=department,
        house=house,
        period_type="monthly",
        period_start__year=year,
    )

    totals = aggregate_amounts(
        monthly_records,
        [
            "work_revenue",
            "program_revenue",
            "other_department_cost",
            "employee_cost",
            "invoice_expenses",
            "ika_cost",
            "gas_cost",
            "company_invoice_cost",
        ],
    )

    # Only company invoice costs reduce operating margin.
    total_revenue = totals["work_revenue"] + totals["program_revenue"]
    total_cost = totals["employee_cost"] + totals["ika_cost"] + totals["gas_cost"] + totals["company_invoice_cost"] + totals["other_department_cost"]
    gross_margin = money(total_revenue - total_cost)

    summary, created = DepartmentFinancialSummary.objects.update_or_create(
        department=department,
        house=house,
        period_type="yearly",
        period_start=date(year, 1, 1),
        defaults={
            **totals,
            "total_revenue": total_revenue,
            "total_cost": total_cost,
            "gross_margin": gross_margin,
        },
    )

    return summary


# --------------------------------------------------
# REBUILD ALL DEPARTMENT SUMMARIES
# --------------------------------------------------

def rebuild_department_financial_summaries(department):
    today = timezone.localdate()
    current_month = today.replace(day=1)

    work_start = WorkEntry.objects.filter(
        service__department=department,
    ).aggregate(
        first_date=Min("work_date"),
    )["first_date"]

    invoice_start = Invoice.objects.filter(
        department=department,
    ).aggregate(
        first_date=Min("invoice_date"),
    )["first_date"]

    existing_start = DepartmentFinancialSummary.objects.filter(
        department=department,
        period_type="monthly",
    ).aggregate(
        first_date=Min("period_start"),
    )["first_date"]

    possible_starts = [
        value
        for value in (
            work_start,
            invoice_start,
            existing_start,
        )
        if value is not None
    ]

    for model, field in [(IKA, "period"), (IkaGift, "period"), (Company_Gas, "date")]:
        first = model.objects.filter(employee__department=department).aggregate(v=Min(field))["v"]
        if first:
            possible_starts.append(first)

    other_start = DepartmentCost.objects.filter(department=department).aggregate(v=Min("cost_date"))["v"]
    if other_start:
        possible_starts.append(other_start)
    kind = PROGRAM_DEPARTMENTS.get(department.name.strip().lower())
    program_houses = set()
    if kind:
        for p in VillaProgram.objects.filter(program_type=kind, house__is_company_property=False, house__customer__isnull=False).select_related("house"):
            possible_starts.append(p.start_date or timezone.localdate(p.house.created_at))
            program_houses.add(p.house_id)
    shared_allocations = shared_villa_allocations(department=department)
    shared_start = shared_allocations.aggregate(v=Min("charge__charge_date"))["v"]
    if shared_start:
        possible_starts.append(shared_start)
    if not possible_starts:
        return

    first_month = min(possible_starts).replace(day=1)

    work_house_ids = WorkEntry.objects.filter(
        service__department=department,
    ).values_list(
        "house_id",
        flat=True,
    ).distinct()

    invoice_house_ids = Invoice.objects.filter(
        department=department,
        house__isnull=False,
    ).values_list(
        "house_id",
        flat=True,
    ).distinct()

    old_summary_house_ids = DepartmentFinancialSummary.objects.filter(
        department=department,
        house__isnull=False,
    ).values_list(
        "house_id",
        flat=True,
    ).distinct()

    house_ids = set(work_house_ids) - {None}
    house_ids.update(invoice_house_ids)
    house_ids.update(old_summary_house_ids)
    house_ids.update(program_houses)
    house_ids.update(shared_allocations.values_list("house_id", flat=True))
    house_ids.update(DepartmentCost.objects.filter(department=department, house__isnull=False).values_list("house_id", flat=True))

    houses = House.objects.filter(
        id__in=house_ids,
    )

    current = first_month
    years = set()

    while current <= current_month:

        # Department total across all villas.
        refresh_department_month(
            department,
            current.year,
            current.month,
            house=None,
        )

        # Department summary for each individual villa.
        for house in houses:
            refresh_department_month(
                department,
                current.year,
                current.month,
                house=house,
            )

        years.add(current.year)
        current = get_next_month(current)

    for year in sorted(years):

        # Department total across all villas.
        refresh_department_year(
            department,
            year,
            house=None,
        )

        # Department summary for each villa.
        for house in houses:
            refresh_department_year(
                department,
                year,
                house=house,
            )


# -----------------------------------------------------------------------------
# SHARED MUNICIPAL WATER TARIFF CALCULATIONS
# -----------------------------------------------------------------------------

def calculate_municipal_water_cost(litres):
    """Price a volume using the shared progressive tiers; returns Decimal or None.

    None means the tariff table is empty, has gaps, or cannot price the volume.
    Prices are EUR per 1,000 litres. Does not include fixed municipal charges.
    """
    from .models import HouseWaterTariff

    volume = Decimal(str(litres))
    if volume < 0:
        return None
    brackets = list(HouseWaterTariff.objects.order_by("from_litres"))
    if not brackets or brackets[0].from_litres != 0:
        return None
    cursor = Decimal("0")
    total = Decimal("0")
    for bracket in brackets:
        if bracket.from_litres != cursor:
            return None
        if bracket.to_litres is not None and bracket.to_litres <= cursor:
            return None
        if volume > cursor:
            end = volume if bracket.to_litres is None else min(volume, bracket.to_litres)
            total += (end - cursor) * bracket.price_per_1000_litres / Decimal("1000")
        if bracket.to_litres is None:
            return money(total)
        cursor = bracket.to_litres
        if volume <= cursor:
            return money(total)
    return None


def compare_house_water_costs(house):
    """Historical comparison based on latest bill and latest tanker delivery.

    A bill reflects a COMPLETED period, not current live tariff usage.
    Does not infer physical source changes or claim verified savings.
    """
    from .models import HouseWaterBill, HouseWaterDelivery

    bill = HouseWaterBill.objects.filter(house=house).order_by("-billing_to", "-pk").first()
    delivery = HouseWaterDelivery.objects.filter(tank__house=house).order_by("-delivery_date", "-pk").first()
    if bill is None or delivery is None or not delivery.litres_delivered:
        return {"status": "insufficient_data", "reason": "A water bill and tanker delivery are needed."}
    municipal = calculate_municipal_water_cost(bill.billed_litres)
    if municipal is None:
        return {"status": "insufficient_data", "reason": "Complete the shared tariff brackets without gaps."}
    tanker_equivalent = money(bill.billed_litres * delivery.total_amount / delivery.litres_delivered)
    return {
        "status": "comparison_available",
        "billing_from": bill.billing_from.isoformat(),
        "billing_to": bill.billing_to.isoformat(),
        "litres": str(bill.billed_litres),
        "estimated_municipal_variable_cost_eur": str(municipal),
        "tanker_equivalent_cost_eur": str(tanker_equivalent),
        "lower_cost_source_for_this_volume": (
            "municipal" if municipal < tanker_equivalent else
            "tank" if tanker_equivalent < municipal else "equal"
        ),
        "note": "Historical whole-volume comparison only. Progressive switching decisions must compare marginal costs; actual bill fees and tanker minimum delivery costs may differ.",
    }


def ika_accrued_cost(record, today=None):
    return money(record.amount) if record.period and record.period <= (today or timezone.localdate()) else ZERO
