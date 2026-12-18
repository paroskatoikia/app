from decimal import Decimal
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from django.db import transaction
from django.utils import timezone

from django.db.models.signals import pre_save, post_save, post_delete
from django.dispatch import receiver

from .models import (
    PendingFinancialRefresh,
    House,
    Department,
    Employee,
    ServiceCategory,
    VillaServicePrice,
    WorkEntry,
    ExtraCheck,
    Invoice,
    VillaSharedCharge,
    VillaProgram,
    StorageMovement, DepartmentCost,
    VillaFinancialSummary, DepartmentFinancialSummary,
)

from .services import (
    monthly_employee_expenses, get_month_dates,
    shared_villa_allocations,
    PROGRAM_DEPARTMENTS, rebuild_department_financial_summaries,
    refresh_villa_month,
    refresh_villa_year,
    rebuild_villa_financial_summaries,
    refresh_department_month,
    refresh_department_year,
)


# --------------------------------------------------
# GENERAL FINANCIAL REFRESH
# --------------------------------------------------

def refresh_period(house_id, department_id, work_date):
    refresh_company_gas_period(work_date)


def refresh_work_entry_related_periods(work_entry):
    refresh_period(
        work_entry.house_id,
        work_entry.service.department_id,
        work_entry.work_date,
    )


# --------------------------------------------------
# VILLA PROGRAMS
# --------------------------------------------------

def _program_values(instance):
    return {"house_id": instance.house_id, "start_date": instance.start_date,
            "end_date": instance.end_date}


def _refresh_program_summaries(*records):
    # Queue both house rebuilds and affected calendar months. Old periods
    # must also be refreshed when a seasonal program is shortened or deleted.
    from .services import get_next_month
    today = timezone.localdate()
    houses = set()
    months = set()
    for record in records:
        if not record or not record["house_id"]:
            continue
        house_id = record["house_id"]
        houses.add(house_id)
        start = record["start_date"]
        if start is None:
            created = House.objects.filter(pk=house_id).values_list("created_at", flat=True).first()
            if created is None:
                continue
            start = timezone.localdate(created)
        end = min(record["end_date"] or today, today)
        if start > end:
            continue
        month = start.replace(day=1)
        while month <= end:
            months.add(month)
            month = get_next_month(month)
    PendingFinancialRefresh.objects.bulk_create(
        [PendingFinancialRefresh(house_key=h) for h in sorted(houses)] +
        [PendingFinancialRefresh(period=m) for m in sorted(months)]
    )


@receiver(pre_save, sender=VillaProgram)
def remember_old_program_house(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        instance._old_program_values = sender.objects.filter(pk=instance.pk).values(
            "house_id", "start_date", "end_date").first() if instance.pk else None


@receiver(post_save, sender=VillaProgram)
def update_villa_program_finances(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        _refresh_program_summaries(getattr(instance, "_old_program_values", None), _program_values(instance))


@receiver(post_delete, sender=VillaProgram)
def delete_villa_program_finances(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        _refresh_program_summaries(_program_values(instance))


# --------------------------------------------------
# WORK ENTRIES
# --------------------------------------------------

@receiver(pre_save, sender=WorkEntry)
def remember_old_work_entry(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    if instance.pk:
        instance._old_financial_values = (
            sender.objects.filter(pk=instance.pk)
            .values(
                "house_id",
                "work_date",
                "service__department_id",
            )
            .first()
        )
    else:
        instance._old_financial_values = None


@receiver(post_save, sender=WorkEntry)
def update_work_entry_finances(sender, instance, created, **kwargs):
    if kwargs.get("raw", False):
        return
    # Work hours affect the allocation of IKA and fuel across all villas.
    old = getattr(instance, "_old_financial_values", None)
    dates = {instance.work_date.replace(day=1)}
    if old:
        dates.add(old["work_date"].replace(day=1))
    for affected_date in dates:
        refresh_company_gas_period(affected_date)


@receiver(post_delete, sender=WorkEntry)
def delete_work_entry_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    refresh_company_gas_period(instance.work_date)


# --------------------------------------------------
# INVOICES
# --------------------------------------------------

@receiver(pre_save, sender=Invoice)
def remember_old_invoice(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    if instance.pk:
        instance._old_financial_values = (
            sender.objects.filter(pk=instance.pk)
            .values("house_id", "invoice_date", "department_id")
            .first()
        )
    else:
        instance._old_financial_values = None


@receiver(post_save, sender=Invoice)
def update_invoice_finances(sender, instance, created, **kwargs):
    if kwargs.get("raw", False):
        return
    old = getattr(instance, "_old_financial_values", None)

    if old:
        refresh_period(
            old["house_id"],
            old["department_id"],
            old["invoice_date"],
        )

    refresh_period(
        instance.house_id,
        instance.department_id,
        instance.invoice_date,
    )


@receiver(post_delete, sender=Invoice)
def delete_invoice_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    refresh_period(
        instance.house_id,
        instance.department_id,
        instance.invoice_date,
    )


# --------------------------------------------------
# VILLA SERVICE CHARGING PRICES
# --------------------------------------------------

@receiver(pre_save, sender=VillaServicePrice)
def remember_old_villa_service_price(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    if instance.pk:
        instance._old_price_values = (
            sender.objects.filter(pk=instance.pk)
            .values("house_id", "service_id")
            .first()
        )
    else:
        instance._old_price_values = None


def refresh_service_price_work(price_values):
    if not price_values:
        return

    entries = WorkEntry.objects.filter(
        house_id=price_values["house_id"],
        service_id=price_values["service_id"],
    ).select_related("service")

    for entry in entries:
        refresh_work_entry_related_periods(entry)


@receiver(post_save, sender=VillaServicePrice)
def update_villa_service_price_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    old = getattr(instance, "_old_price_values", None)

    if old:
        refresh_service_price_work(old)

    refresh_service_price_work({
        "house_id": instance.house_id,
        "service_id": instance.service_id,
    })


@receiver(post_delete, sender=VillaServicePrice)
def delete_villa_service_price_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    refresh_service_price_work({
        "house_id": instance.house_id,
        "service_id": instance.service_id,
    })


# --------------------------------------------------
# EMPLOYEE PAY RATE CHANGES
# --------------------------------------------------

@receiver(pre_save, sender=Employee)
def remember_old_employee_rate(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    """
    Remember the previous employee salary settings.

    salary_rate is a Python property, not a database field.
    Therefore, retrieve the actual salary fields instead.
    """

    if instance.pk:
        instance._old_salary_values = (
            sender.objects.filter(pk=instance.pk)
            .values(
                "salary_type",
                "hourly_rate",
                "daily_rate",
                "monthly_salary",
            )
            .first()
        )
    else:
        instance._old_salary_values = None


def refresh_employee_work_summaries(employee_id):
    """
    Refresh summaries for periods where this employee has work entries.

    Do not update WorkEntry.employee_cost or its salary snapshots.
    Historical costs remain exactly as originally recorded.
    """

    entries = WorkEntry.objects.filter(
        employee_id=employee_id,
    ).select_related(
        "house",
        "service__department",
    )

    seen = set()

    for entry in entries:
        key = (
            entry.house_id,
            entry.service.department_id,
            entry.work_date,
        )

        if key in seen:
            continue

        seen.add(key)

        refresh_work_entry_related_periods(entry)


@receiver(post_save, sender=Employee)
def update_employee_rate_finances(sender, instance, created, **kwargs):
    if kwargs.get("raw", False):
        return
    """
    Refresh affected financial summaries when an employee's
    salary type or applicable salary rate changes.

    Existing WorkEntry salary snapshots are not modified.
    """

    old = getattr(instance, "_old_salary_values", None)

    # New employees have no previous salary settings to compare.
    if not old:
        return

    old_rate = {
        "hourly": old["hourly_rate"],
        "daily": old["daily_rate"],
        "monthly": old["monthly_salary"],
    }.get(old["salary_type"], Decimal("0.00"))

    if (
        old["salary_type"] != instance.salary_type
        or old_rate != instance.salary_rate
    ):
        refresh_employee_work_summaries(instance.pk)





# --------------------------------------------------
# COMPANY GAS FINANCIAL REFRESH
# --------------------------------------------------

from .models import Company_Gas


_pending_months = ContextVar("financial_pending_months", default=None)

@contextmanager
def batch_financial_refresh():
    with transaction.atomic():
        yield


def refresh_company_gas_period(expense_date):
    if expense_date:
        PendingFinancialRefresh.objects.create(period=expense_date.replace(day=1))


def _refresh_month(period):
    year, month = period.year, period.month
    start, end = get_month_dates(year, month)
    allocations = monthly_employee_expenses(year, month)
    # Include previous summary keys so moved/deleted records clear old totals.
    work = WorkEntry.objects.filter(work_date__range=(start, end))
    invoices = Invoice.objects.filter(invoice_date__range=(start, end))
    pairs = set(work.values_list("house_id", "service__department_id"))
    pairs.update(invoices.values_list("house_id", "department_id"))
    # The original shared source has no villa. The posted allocation rows
    # identify every actual recipient, including villas with no other activity.
    pairs.update(
        shared_villa_allocations(start=start, end=end)
        .values_list("house_id", "charge__department_id")
    )
    pairs.update(DepartmentCost.objects.filter(cost_date__range=(start, end)).values_list("house_id", "department_id"))
    pairs.update((h, None) for h in ExtraCheck.objects.filter(check_date__range=(start, end)).values_list("house_id", flat=True))
    pairs.update(allocations)
    pairs.update(DepartmentFinancialSummary.objects.filter(period_type="monthly", period_start=start).values_list("house_id", "department_id"))
    from .material_billing import customer_movements
    pairs.update((h, None) for h in customer_movements(start=start, cutoff=end).values_list("house_id", flat=True))
    program_departments = {}
    for department in Department.objects.all():
        kind = PROGRAM_DEPARTMENTS.get(department.name.strip().lower())
        if kind:
            program_departments.setdefault(kind, []).append(department.pk)
    for program in VillaProgram.objects.filter(house__is_company_property=False, house__customer__isnull=False).select_related("house"):
        if (program.start_date or timezone.localdate(program.house.created_at)) <= end and (not program.end_date or program.end_date >= start):
            pairs.add((program.house_id, None))
            pairs.update((program.house_id, d) for d in program_departments.get(program.program_type, []))
    house_ids = {h for h, d in pairs if h is not None}
    house_ids.update(VillaFinancialSummary.objects.filter(period_type="monthly", period_start=start).values_list("house_id", flat=True))
    pairs.update((None, d) for h, d in list(pairs) if d is not None)
    houses = House.objects.in_bulk(house_ids)
    departments = Department.objects.in_bulk({d for h, d in pairs if d is not None})
    for house in houses.values():
        refresh_villa_month(house, year, month, allocations=allocations)
        refresh_villa_year(house, year, rebuild=False)
    for h, d in sorted(pairs, key=lambda pair: (pair[1] or 0, pair[0] or 0)):
        if d not in departments or (h is not None and h not in houses):
            continue
        house = houses.get(h)
        refresh_department_month(departments[d], year, month, house=house, allocations=allocations)
        refresh_department_year(departments[d], year, house=house, rebuild=False)


@receiver(pre_save, sender=Company_Gas)
def remember_old_company_gas(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return

    if instance.pk:
        instance._old_gas_values = (
            sender.objects.filter(pk=instance.pk)
            .values("date", "employee_id", "price_total")
            .first()
        )
    else:
        instance._old_gas_values = None


@receiver(post_save, sender=Company_Gas)
def update_company_gas_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return

    old = getattr(instance, "_old_gas_values", None)

    if old:
        old_date = old["date"]

        if (
            old_date.year,
            old_date.month,
        ) != (
            instance.date.year,
            instance.date.month,
        ):
            refresh_company_gas_period(old_date)

    refresh_company_gas_period(instance.date)


@receiver(post_delete, sender=Company_Gas)
def delete_company_gas_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return

    refresh_company_gas_period(instance.date)


from .models import IKA, IkaGift

@receiver(pre_save, sender=IKA)
@receiver(pre_save, sender=IkaGift)
def remember_old_ika_period(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        instance._old_ika_period = sender.objects.filter(pk=instance.pk).values_list("period", flat=True).first() if instance.pk else None

@receiver(post_save, sender=IKA)
@receiver(post_save, sender=IkaGift)
@receiver(post_delete, sender=IKA)
@receiver(post_delete, sender=IkaGift)
def refresh_ika_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    with batch_financial_refresh():
        for period in {instance.period, getattr(instance, "_old_ika_period", None)} - {None}:
            refresh_company_gas_period(period)



# STORAGE MATERIAL REVENUE

def _material_period(values):
    if not values or not values["house_id"] or values["movement_type"] != "issue" or values["selling_price"] is None:
        return None
    day = values["movement_date"] or timezone.localtime(values["created_at"]).date()
    return values["house_id"], day.replace(day=1)


def _material_values(instance):
    return {field: getattr(instance, field) for field in (
        "house_id", "movement_type", "selling_price", "movement_date", "created_at"
    )}


def refresh_material_periods(periods):
    for period in {item[1] for item in periods if item is not None}:
        refresh_company_gas_period(period)


@receiver(pre_save, sender=StorageMovement)
def remember_old_material_period(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    old = sender.objects.filter(pk=instance.pk).values(
        "house_id", "movement_type", "selling_price", "movement_date", "created_at"
    ).first() if instance.pk else None
    instance._old_material_period = _material_period(old)


@receiver(post_save, sender=StorageMovement)
def update_material_finances(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        refresh_material_periods({getattr(instance, "_old_material_period", None), _material_period(_material_values(instance))})


@receiver(post_delete, sender=StorageMovement)
def delete_material_finances(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        refresh_material_periods({_material_period(_material_values(instance))})

# OTHER DEPARTMENT EXPENSES
@receiver(pre_save, sender=DepartmentCost)
def remember_old_department_cost(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        instance._old_cost_values = sender.objects.filter(pk=instance.pk).values("house_id", "department_id", "cost_date").first() if instance.pk else None


@receiver(post_save, sender=DepartmentCost)
def update_department_cost_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    old = getattr(instance, "_old_cost_values", None)
    if old:
        refresh_period(old["house_id"], old["department_id"], old["cost_date"])
    refresh_period(instance.house_id, instance.department_id, instance.cost_date)


@receiver(post_delete, sender=DepartmentCost)
def delete_department_cost_finances(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        house_id, department_id, day = instance.house_id, instance.department_id, instance.cost_date
        refresh_period(house_id, department_id, day)


# EXTRA CHECK FLAT FEES
@receiver(pre_save, sender=ExtraCheck)
def remember_old_extra_check(sender, instance, **kwargs):
    if not kwargs.get("raw", False):
        instance._old_extra_check = sender.objects.filter(pk=instance.pk).values(
            "house_id", "check_date", "flat_fee"
        ).first() if instance.pk else None


@receiver(post_save, sender=ExtraCheck)
def update_extra_check_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False):
        return
    old = getattr(instance, "_old_extra_check", None)
    current = {"house_id": instance.house_id, "check_date": instance.check_date, "flat_fee": instance.flat_fee}
    if old == current:
        return
    periods = {instance.check_date.replace(day=1)}
    if old:
        periods.add(old["check_date"].replace(day=1))
    for period in periods:
        refresh_company_gas_period(period)


@receiver(post_delete, sender=ExtraCheck)
def delete_extra_check_finances(sender, instance, **kwargs):
    refresh_company_gas_period(instance.check_date)


# --------------------------------------------------
# POSTED SHARED VILLA CHARGES
# --------------------------------------------------

@receiver(post_save, sender=VillaSharedCharge, dispatch_uid="core.shared_villa_charge_finances")
def update_shared_villa_charge_finances(sender, instance, **kwargs):
    if kwargs.get("raw", False) or not instance.posted_at:
        return
    # The posting service saves the allocations before setting posted_at.
    # This append-only request is written in the same DB transaction as
    # the complete ledger entry, so a failed submission cannot leave a
    # refresh request behind. The existing worker refreshes the entire
    # affected month, including every villa and associated department.
    # Do not use on_commit here: queue creation must be atomic with posting.
    refresh_company_gas_period(instance.charge_date)
