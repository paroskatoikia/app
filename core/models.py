from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, FileExtensionValidator
from django.db import models, transaction

import os
import re
import unicodedata

from decimal import Decimal
from django.core.files.storage import default_storage


class Ownership(models.TextChoices):
    COMPANY = "company", "Company"
    CUSTOMER = "customer", "Customer"


def validate_ownership(record):
    if record.ownership == Ownership.COMPANY:
        if record.house_id:
            raise ValidationError({"house": "Company records must not have a villa."})
    elif record.ownership == Ownership.CUSTOMER:
        if not record.house_id or not record.house.customer_id or record.house.is_company_property:
            raise ValidationError({"house": "Select a customer villa."})


MONEY_VALIDATORS = [MinValueValidator(Decimal("0.00"))]


class Customer(models.Model):
    name = models.CharField(max_length=200)
    company_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    tax_number = models.CharField(max_length=50, blank=True)
    notes = models.TextField(blank=True)
    is_confidential = models.BooleanField(
        default=False,
        help_text="Exclude this customer and associated villas from standard frontend views and statistics once confidential filtering is enabled.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class House(models.Model):
    """A managed villa. The Python model name stays House to simplify migrations."""



    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="villas", null=True, blank=True
    )
    name = models.CharField(max_length=200)

    is_company_property = models.BooleanField(default=False, help_text="Invoices for this property are company expenses.")

    def clean(self):
        super().clean()
        if not self.is_company_property and not self.customer_id:
            raise ValidationError({"customer": "A customer is required for customer villas."})
        if self.is_company_property and self.customer_id:
            raise ValidationError({"customer": "Company properties must not have a customer."})

    area = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)






    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Villa"
        verbose_name_plural = "Villas"

    def __str__(self):
        return self.name


class HouseInfo(models.Model):
    house = models.OneToOneField(
        House,
        on_delete=models.CASCADE,
        related_name="info"
    )

    # Wi-Fi
    wifi_name = models.CharField(max_length=200, blank=True)
    wifi_password = models.CharField(max_length=255, blank=True)

    # Alarm
    alarm_code = models.CharField(max_length=100, blank=True)
    alarm_company = models.CharField(max_length=200, blank=True)
    alarm_phone = models.CharField(max_length=50, blank=True)

    # Water supply information
    water_meter_number = models.CharField(
        "Αριθμός Ρολογιού",
        max_length=100,
        blank=True,
        db_index=True,
    )

    water_supply_number = models.CharField(
        "Αριθμός Παροχής",
        max_length=100,
        blank=True,
    )

    # Electricity supply information
    electricity_meter_number = models.CharField(
        "Αριθμός Ρολογιού",
        max_length=100,
        blank=True,
        db_index=True,
    )

    electricity_supply_number = models.CharField(
        "Αριθμός Παροχής",
        max_length=100,
        blank=True,
    )

    # Access and emergency information
    access_instructions = models.TextField(blank=True)
    emergency_notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "House Information"
        verbose_name_plural = "House Information"

    def __str__(self):
        return f"Information - {self.house.name}"



class HouseTechnician(models.Model):
    TECHNICIAN_TYPES = [
        ("plumber", "Plumber"),
        ("electrician", "Electrician"),
        ("general", "General Technician"),
        ("pool", "Pool Technician"),
        ("air_conditioning", "Air Conditioning"),
        ("gardener", "Gardener"),
        ("other", "Other"),
    ]

    house_info = models.ForeignKey(
        HouseInfo,
        on_delete=models.CASCADE,
        related_name="technicians"
    )

    technician_type = models.CharField(
        max_length=30,
        choices=TECHNICIAN_TYPES,
        default="general"
    )

    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=50)
    company = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["technician_type", "name"]

    def __str__(self):
        return f"{self.name} - {self.get_technician_type_display()}"



from django.core.exceptions import ValidationError
from django.db import models


# -----------------------------------------------------------------------------
# VILLA UTILITIES: water operations, water bills and electricity bills
# -----------------------------------------------------------------------------
# Municipal readings are cumulative meter readings, not interval consumption.
# Tank readings are visual estimates, not exact measured litres.

class HouseWaterReading(models.Model):
    house = models.ForeignKey(
        House, on_delete=models.CASCADE, related_name="water_readings"
    )
    reading_date = models.DateTimeField()
    meter_litres = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Cumulative municipal meter reading in litres (not usage since last visit).",
    )
    checked_by = models.CharField(max_length=150, blank=True)
    notes = models.TextField(blank=True)
    photo = models.ImageField(upload_to="checks/%Y/%m/", blank=True, max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reading_date", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["house", "reading_date"],
                name="unique_house_municipal_reading_datetime",
            ),
        ]

    @property
    def previous_reading(self):
        return type(self).objects.filter(
            house_id=self.house_id,
            reading_date__lt=self.reading_date,
        ).order_by("-reading_date", "-pk").first()

    @property
    def consumption_litres(self):
        previous = self.previous_reading
        if previous is None:
            return None
        difference = self.meter_litres - previous.meter_litres
        # A negative difference requires investigation (meter reset/replacement).
        return difference if difference >= 0 else None

    @property
    def daily_average_litres(self):
        previous = self.previous_reading
        if previous is None or self.consumption_litres is None:
            return None
        elapsed_days = Decimal(str(
            (self.reading_date - previous.reading_date).total_seconds()
        )) / Decimal("86400")
        if elapsed_days <= 0:
            return None
        return self.consumption_litres / elapsed_days

    def __str__(self):
        return f"{self.house.name} - {self.reading_date} - {self.meter_litres} L"


class HouseWaterTank(models.Model):
    house = models.ForeignKey(
        House, on_delete=models.CASCADE, related_name="water_tanks"
    )
    name = models.CharField(max_length=100, default="Main Water Tank")
    capacity_litres = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    minimum_level_litres = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    notes = models.TextField(blank=True)

    def clean(self):
        super().clean()
        if (self.capacity_litres is not None
                and self.minimum_level_litres is not None
                and self.minimum_level_litres > self.capacity_litres):
            raise ValidationError({
                "minimum_level_litres": "Minimum level cannot exceed tank capacity."
            })

    def __str__(self):
        return f"{self.house.name} - {self.name}"


class HouseWaterTankReading(models.Model):
    LEVEL_CHOICES = [
        ("full", "Full"),
        ("three_quarters", "About 3/4 full"),
        ("half", "About half full"),
        ("quarter", "About 1/4 full"),
        ("nearly_empty", "Nearly empty"),
        ("empty", "Empty"),
        ("unknown", "Unable to determine"),
    ]
    # These fractions are illustrative estimates, not meter measurements.
    LEVEL_FRACTIONS = {
        "full": Decimal("1"),
        "three_quarters": Decimal("0.75"),
        "half": Decimal("0.50"),
        "quarter": Decimal("0.25"),
        "nearly_empty": Decimal("0.10"),
        "empty": Decimal("0"),
    }

    tank = models.ForeignKey(
        HouseWaterTank, on_delete=models.CASCADE, related_name="level_readings"
    )
    reading_date = models.DateTimeField()
    visual_level = models.CharField(max_length=20, choices=LEVEL_CHOICES)
    checked_by = models.CharField(max_length=150, blank=True)
    notes = models.TextField(blank=True)
    photo = models.ImageField(upload_to="checks/%Y/%m/", blank=True, max_length=500)

    @property
    def estimated_litres(self):
        fraction = self.LEVEL_FRACTIONS.get(self.visual_level)
        if fraction is None:
            return None
        return self.tank.capacity_litres * fraction

    class Meta:
        ordering = ["-reading_date", "-pk"]

    def __str__(self):
        return f"{self.tank} - {self.get_visual_level_display()}"


class HouseWaterDelivery(models.Model):
    tank = models.ForeignKey(
        HouseWaterTank, on_delete=models.PROTECT, related_name="deliveries"
    )
    delivery_date = models.DateField()
    supplier_name = models.CharField(max_length=200)
    supplier_phone = models.CharField(max_length=50, blank=True)
    litres_delivered = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    water_cost = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=MONEY_VALIDATORS,
        help_text="Water charge excluding separately entered delivery fee.",
    )
    delivery_fee = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0"),
        validators=MONEY_VALIDATORS,
    )
    # Actual amount on the supplier invoice, including any taxes/other fees.
    total_amount = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=MONEY_VALIDATORS,
    )
    invoice_pdf = models.FileField(
        upload_to="villa_water_invoices/%Y/%m/", blank=True, null=True
    )
    notes = models.TextField(blank=True)

    @property
    def price_per_litre(self):
        if not self.litres_delivered:
            return None
        return self.total_amount / self.litres_delivered

    class Meta:
        ordering = ["-delivery_date", "-pk"]

    def __str__(self):
        return f"{self.tank.house.name} - {self.supplier_name} - {self.litres_delivered} L"


class HouseWaterSourcePeriod(models.Model):
    SOURCE_CHOICES = [
        ("municipal", "Municipal supply"),
        ("tank", "Storage tank supply"),
    ]
    house = models.ForeignKey(
        House, on_delete=models.CASCADE, related_name="water_source_periods"
    )
    source = models.CharField(max_length=12, choices=SOURCE_CHOICES)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    def clean(self):
        super().clean()
        if self.ended_at and self.started_at and self.ended_at <= self.started_at:
            raise ValidationError({"ended_at": "End must be after start."})
        # Reject overlapping source periods for the same villa.
        if self.house_id and self.started_at:
            overlap = type(self).objects.filter(house_id=self.house_id)
            if self.pk:
                overlap = overlap.exclude(pk=self.pk)
            overlap = overlap.filter(
                models.Q(ended_at__isnull=True) | models.Q(ended_at__gt=self.started_at)
            )
            if self.ended_at:
                overlap = overlap.filter(started_at__lt=self.ended_at)
            if overlap.exists():
                raise ValidationError("Water source periods for a villa cannot overlap.")

    class Meta:
        ordering = ["-started_at", "-pk"]

    def __str__(self):
        return f"{self.house.name} - {self.get_source_display()} - {self.started_at}"


class HouseWaterTariff(models.Model):
    """Shared progressive municipal water price bracket for ALL villas.

    Ranges are [from_litres, to_litres); blank to_litres means unlimited.
    Prices are EUR per 1,000 litres (equivalent to EUR per m³).
    """
    from_litres = models.DecimalField(
        "From (litres)", max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    to_litres = models.DecimalField(
        "To (litres) — leave blank for unlimited",
        max_digits=14, decimal_places=2, null=True, blank=True,
    )
    price_per_1000_litres = models.DecimalField(
        "Price (€ per 1,000 litres)", max_digits=12, decimal_places=4,
        validators=[MinValueValidator(Decimal("0"))],
    )

    def clean(self):
        super().clean()
        if self.to_litres is not None and self.to_litres <= self.from_litres:
            raise ValidationError({"to_litres": "Must exceed the From value."})
        if self.from_litres is None:
            return
        others = type(self).objects.exclude(pk=self.pk)
        # Half-open intervals: 0–1000 and 1000–2000 touch, but do not overlap.
        for other in others:
            if (self.to_litres is None or other.from_litres < self.to_litres) and (
                other.to_litres is None or self.from_litres < other.to_litres
            ):
                raise ValidationError("This bracket overlaps another water tariff bracket.")

    class Meta:
        ordering = ["from_litres"]
        verbose_name = "Shared water tariff bracket"
        verbose_name_plural = "Shared water tariff brackets"

    def __str__(self):
        end = f"{self.to_litres:g}" if self.to_litres is not None else "unlimited"
        return f"{self.from_litres:g}–{end} L: €{self.price_per_1000_litres}/1,000 L"


class HouseWaterBill(models.Model):
    house = models.ForeignKey(
        House, on_delete=models.CASCADE, related_name="water_bills"
    )
    billing_from = models.DateField()
    billing_to = models.DateField()
    invoice_date = models.DateField(null=True, blank=True)
    invoice_number = models.CharField(max_length=100, blank=True)
    meter_start_litres = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    meter_end_litres = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    # Actual billed consumption; may differ from staff reading intervals.
    billed_litres = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    total_amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=MONEY_VALIDATORS,
    )
    invoice_pdf = models.FileField(
        upload_to="villa_municipal_water_bills/%Y/%m/", blank=True, null=True
    )
    meter_number = models.CharField(
        "Αριθμός Ρολογιού",
        max_length=100,
        blank=True,
        db_index=True,
    )

    supply_number = models.CharField(
        "Αριθμός Παροχής",
        max_length=100,
        blank=True,
    )
    notes = models.TextField(blank=True)

    def clean(self):
        super().clean()
        if self.billing_from and self.billing_to and self.billing_to < self.billing_from:
            raise ValidationError({"billing_to": "Must not precede billing_from."})
        if (self.meter_start_litres is not None and self.meter_end_litres is not None
                and self.meter_end_litres < self.meter_start_litres):
            raise ValidationError({"meter_end_litres": "Check meter replacement or reset."})

    @property
    def effective_price_per_1000_litres(self):
        if not self.billed_litres:
            return None
        return self.total_amount * Decimal("1000") / self.billed_litres

    class Meta:
        ordering = ["-billing_to", "-pk"]

    def __str__(self):
        return f"{self.house.name} - Water - {self.billing_from} to {self.billing_to}"


class HouseElectricityBill(models.Model):
    house = models.ForeignKey(
        House, on_delete=models.CASCADE, related_name="electricity_bills"
    )
    provider_name = models.CharField(max_length=200, blank=True)
    billing_from = models.DateField()
    billing_to = models.DateField()
    invoice_date = models.DateField(null=True, blank=True)
    invoice_number = models.CharField(max_length=100, blank=True)
    consumption_kwh = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )
    total_amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=MONEY_VALIDATORS,
    )
    invoice_pdf = models.FileField(
        upload_to="villa_electricity_bills/%Y/%m/", blank=True, null=True
    )
    meter_number = models.CharField(
        "Αριθμός Ρολογιού",
        max_length=100,
        blank=True,
        db_index=True,
    )

    supply_number = models.CharField(
        "Αριθμός Παροχής",
        max_length=100,
        blank=True,
    )
    notes = models.TextField(blank=True)

    def clean(self):
        super().clean()
        if self.billing_from and self.billing_to and self.billing_to < self.billing_from:
            raise ValidationError({"billing_to": "Must not precede billing_from."})

    @property
    def effective_price_per_kwh(self):
        if not self.consumption_kwh:
            return None
        return self.total_amount / self.consumption_kwh

    class Meta:
        ordering = ["-billing_to", "-pk"]

    def __str__(self):
        return f"{self.house.name} - Electricity - {self.billing_from} to {self.billing_to}"


class VillaProgram(models.Model):
    """
    A program assigned to an individual villa.

    BP, Gardening and Pool all use monthly prices.
    All programs can have optional start and end dates.
    """

    PROGRAM_CHOICES = [
        ("bp", "Basic Property Management "),
        ("gardening", "Gardening Maintenance "),
        ("pool", "Pool Maintenance"),
        ("photovoltaic", "Photovoltaic Park Management"),
        ("desalination", "Υπηρεσίες Αφαλάτωσης"),
    ]

    house = models.ForeignKey(
        House,
        on_delete=models.CASCADE,
        related_name="programs",
    )

    program_type = models.CharField(
        max_length=20,
        choices=PROGRAM_CHOICES,
    )

    # Monthly price for all programs.
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=MONEY_VALIDATORS,
    )

    # Optional dates for all programs.
    start_date = models.DateField(
        null=True,
        blank=True,
    )

    end_date = models.DateField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["program_type", "start_date", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(start_date__isnull=True) | models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date")),
                name="villa_program_valid_dates",
            ),
        ]

    def clean(self):
        super().clean()
        from calendar import monthrange
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The end date cannot be earlier than the start date."})
        if not self.house_id or not self.program_type:
            return
        others = type(self).objects.filter(house_id=self.house_id, program_type=self.program_type).exclude(pk=self.pk)
        if self.start_date:
            others = others.filter(models.Q(end_date__isnull=True) | models.Q(end_date__gte=self.start_date.replace(day=1)))
        if self.end_date:
            last_day = self.end_date.replace(day=monthrange(self.end_date.year, self.end_date.month)[1])
            others = others.filter(models.Q(start_date__isnull=True) | models.Q(start_date__lte=last_day))
        if others.exists():
            raise ValidationError("Programs of the same type for this villa cannot overlap in a billing month.")

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.house_id:
            House.objects.select_for_update().get(pk=self.house_id)
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.house.name} - {self.get_program_type_display()}"


class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ServiceCategory(models.Model):
    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, related_name="services"
    )
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("department", "name")

    def __str__(self):
        return f"{self.department.name} - {self.name}"


class VillaServicePrice(models.Model):
    """Customer charge rate for one service at one particular villa."""

    house = models.ForeignKey(
        House, on_delete=models.CASCADE, related_name="service_prices"
    )
    service = models.ForeignKey(
        ServiceCategory, on_delete=models.PROTECT, related_name="villa_prices"
    )
    hourly_price = models.DecimalField(
        max_digits=10, decimal_places=2, validators=MONEY_VALIDATORS
    )


    class Meta:
        ordering = ["house__name", "service__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["house", "service"],
                name="unique_villa_service_price",
            )
        ]

    def __str__(self):
        return f"{self.house} - {self.service}: {self.hourly_price}/hour"


class Employee(models.Model):
    SALARY_TYPES = [
        ("hourly", "Hourly"),
        ("daily", "Daily"),
        ("monthly", "Monthly Salary"),
    ]

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)

    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, related_name="employees"
    )

    salary_type = models.CharField(
        max_length=20, choices=SALARY_TYPES, default="hourly"
    )

    hourly_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=MONEY_VALIDATORS,
    )

    daily_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=MONEY_VALIDATORS,
    )

    monthly_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=MONEY_VALIDATORS,
    )

    hire_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["last_name", "first_name"]

    def __str__(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def salary_rate(self):
        return {
            "hourly": self.hourly_rate,
            "daily": self.daily_rate,
            "monthly": self.monthly_salary,
        }.get(self.salary_type, Decimal("0.00"))

    def calculate_work_cost(self, hours=0):
        """Calculate employee cost using recorded hours."""

        hours = Decimal(str(hours or 0))

        if self.salary_type == "hourly":
            hourly_cost = self.hourly_rate

        elif self.salary_type == "daily":
            hourly_cost = self.daily_rate / Decimal("8")

        elif self.salary_type == "monthly":
            hourly_cost = self.monthly_salary / Decimal("208")

        else:
            hourly_cost = Decimal("0.00")

        return hours * hourly_cost


class EmployeeGroup(models.Model):
    """Reusable employee selection template; does not change work records."""

    name = models.CharField(max_length=200, unique=True)
    employees = models.ManyToManyField(Employee, related_name="work_groups")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Employee group"
        verbose_name_plural = "Employee groups"

    def __str__(self):
        return self.name


from django.utils import timezone
from calendar import month_name


class MonthlyEmployeeExpense(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="%(class)s_records")
    period = models.DateField(null=True, blank=True, editable=False, db_index=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"), validators=MONEY_VALIDATORS)
    notes = models.TextField(blank=True)

    class Meta:
        abstract = True
        ordering = ["-period", "employee"]
        constraints = [models.UniqueConstraint(fields=["employee", "period"], name="%(class)s_employee_period_unique")]

    def clean(self):
        super().clean()
        if self.period is None or self.period.day != 1:
            raise ValidationError("Select a valid contribution month.")
        if self.period > timezone.localdate().replace(day=1):
            raise ValidationError("Future months are not allowed.")
        if self.employee_id and type(self).objects.filter(employee_id=self.employee_id, period=self.period).exclude(pk=self.pk).exists():
            raise ValidationError("An entry already exists for this employee and month.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.employee} - {self.period:%B %Y}" if self.period else f"{self.employee} - legacy"


class IKA(MonthlyEmployeeExpense):
    class Meta(MonthlyEmployeeExpense.Meta):
        verbose_name = "IKA"
        verbose_name_plural = "IKA"


class IkaGift(MonthlyEmployeeExpense):
    class Meta(MonthlyEmployeeExpense.Meta):
        verbose_name = "IKA Gift"
        verbose_name_plural = "IKA Gifts"


class Company_Gas(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="gas_records")
    gas_type = models.CharField(max_length=20, choices=[("petrol", "Petrol (Unleaded)"), ("diesel", "Diesel"), ("lpg", "LPG"), ("other", "Other")], default="other")
    price_total = models.DecimalField(max_digits=12, decimal_places=2, validators=MONEY_VALIDATORS)
    date = models.DateField()
    invoice_pdf = models.FileField(upload_to="company_gas/%Y/%m/", blank=True, validators=[FileExtensionValidator(["pdf"])])
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-date"]
        verbose_name = "Company Gas"
        verbose_name_plural = "Company Gas"

    def __str__(self):
        return f"{self.employee} - {self.date} - {self.price_total} EUR"


class WorkEntry(models.Model):
    """Daily work record with separate historical cost and revenue snapshots."""

    employee = models.ForeignKey(
        Employee, on_delete=models.PROTECT, related_name="work_entries"
    )

    ownership = models.CharField(max_length=10, choices=Ownership.choices, db_index=True, default=Ownership.CUSTOMER)

    house = models.ForeignKey(
        House, on_delete=models.PROTECT, related_name="work_entries", null=True, blank=True
    )

    service = models.ForeignKey(
        ServiceCategory, on_delete=models.PROTECT, related_name="work_entries"
    )

    special_project = models.ForeignKey(
        "SpecialProject", on_delete=models.PROTECT, related_name="work_entries",
        null=True, blank=True,
    )

    extra_check = models.ForeignKey(
        "ExtraCheck", on_delete=models.CASCADE, related_name="work_entries",
        null=True, blank=True,
    )

    work_date = models.DateField()

    hours = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=MONEY_VALIDATORS,
    )

    description = models.TextField(blank=True)

    additional_charges = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=MONEY_VALIDATORS,
        verbose_name="Additional charges (€)",
    )

    additional_charges_notes = models.TextField(
        blank=True,
        verbose_name="Additional charges notes",
        help_text="Enter purchased items, supplier names and other details.",
    )

    is_special = models.BooleanField(default=False, help_text="Use an agreed flat customer charge instead of hourly pricing.")
    special_fee = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        validators=MONEY_VALIDATORS,
        help_text="Agreed service charge for this entry, excluding additional charges.",
    )

    # Employee-cost snapshot: what the company pays for this employee's work.
    employee_salary_type_snapshot = models.CharField(
        max_length=20,
        choices=Employee.SALARY_TYPES,
        blank=True,
    )

    employee_rate_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )

    employee_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    # Villa-revenue snapshot: what you charge the customer.
    customer_hourly_rate_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )

    customer_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )




    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-work_date"]
        constraints = [models.CheckConstraint(condition=(models.Q(ownership="company", house__isnull=True) | models.Q(ownership="customer", house__isnull=False)), name="work_entry_ownership_house"), models.CheckConstraint(condition=models.Q(special_project__isnull=True) | models.Q(extra_check__isnull=True), name="work_entry_one_special_type")]

    def clean(self):
        super().clean()
        validate_ownership(self)
        if self.is_special:
            if self.ownership != Ownership.CUSTOMER or self.special_project_id or self.extra_check_id:
                raise ValidationError({"is_special": "Special pricing is only available for ordinary customer work."})
            if self.special_fee is None or self.special_fee < 0:
                raise ValidationError({"special_fee": "Enter a non-negative agreed flat fee."})
        elif self.special_fee is not None:
            raise ValidationError({"special_fee": "Clear the flat fee when special pricing is disabled."})
        previous = type(self).objects.filter(pk=self.pk).first() if self.pk else None
        if previous and VillaSharedWorkSource.objects.filter(
            work_entry_id=self.pk, charge__posted_at__isnull=False
        ).exists():
            raise ValidationError("This work entry belongs to a posted shared charge. Correct it through the shared-charge workflow.")
        if previous and previous.special_project_id != self.special_project_id:
            raise ValidationError({"special_project": "The original project link cannot be changed."})
        if previous and previous.extra_check_id != self.extra_check_id:
            raise ValidationError({"extra_check": "The original check link cannot be changed."})
        if self.extra_check_id:
            check = self.extra_check
            if self.special_project_id:
                raise ValidationError({"extra_check": "Select only one special work type."})
            if self.ownership != Ownership.CUSTOMER or self.house_id != check.house_id:
                raise ValidationError({"extra_check": "Select a check belonging to this villa."})
            if self.work_date != check.check_date:
                raise ValidationError({"work_date": "Use the date of the extra check."})
            if self.additional_charges:
                raise ValidationError({"additional_charges": "The extra check fee is recorded separately."})
        elif self.service_id and self.service.name == "Extra Check":
            raise ValidationError({"service": "Select an extra check for this service."})
        if self.special_project_id:
            project = self.special_project
            if self.ownership != Ownership.CUSTOMER or self.house_id != project.house_id:
                raise ValidationError({"special_project": "Select a project belonging to this villa."})
            if not previous and project.status not in ("accepted", "in_progress"):
                raise ValidationError({"special_project": "Select an active project."})
            if project.billing_method == "fixed" and self.additional_charges:
                raise ValidationError({"additional_charges": "Fixed-price project work cannot add customer charges."})
        elif self.service_id and self.service.name == "Construction Work":
            raise ValidationError({"service": "Select a construction project for this service."})
        if self.ownership == Ownership.COMPANY and self.additional_charges:
            raise ValidationError({"additional_charges": "Record internal purchases as company expenses."})

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.special_project_id:
            self.special_project = SpecialProject.objects.select_for_update().get(pk=self.special_project_id)
        if self.extra_check_id:
            self.extra_check = ExtraCheck.objects.select_for_update().get(pk=self.extra_check_id)
        self.clean()
        if self.extra_check_id:
            self.service, _ = ServiceCategory.objects.get_or_create(
                department_id=self.employee.department_id, name="Extra Check",
                defaults={"description": "Extra check allocated to the employee's department."},
            )
        if self.special_project_id:
            self.service, _ = ServiceCategory.objects.get_or_create(
                department_id=self.employee.department_id, name="Construction Work",
                defaults={"description": "Project work allocated to the employee's department."},
            )
        is_new = self._state.adding

        if is_new:
            # Freeze employee pay terms when this work is first recorded.
            self.employee_salary_type_snapshot = self.employee.salary_type
            self.employee_rate_snapshot = self.employee.salary_rate

            # Freeze the villa's service rate at the time of this report.
            villa_price = VillaServicePrice.objects.filter(
                house=self.house,
                service=self.service,
            ).first()

            self.customer_hourly_rate_snapshot = (
                (self.special_project.hourly_charge or Decimal("0.00"))
                if self.special_project_id and self.special_project.billing_method == "actual"
                else Decimal("0.00") if self.special_project_id or self.extra_check_id
                else villa_price.hourly_price if villa_price else Decimal("0.00")
            )

        # Recalculate using the frozen rates, not today's prices.
        rate = self.employee_rate_snapshot or Decimal("0.00")
        salary_type = self.employee_salary_type_snapshot
        hours = Decimal(self.hours or 0)

        if salary_type == "hourly":
            hourly_cost = rate

        elif salary_type == "daily":
            hourly_cost = rate / Decimal("8")

        elif salary_type == "monthly":
            # 8 hours/day × 6 days/week × 52 weeks/year ÷ 12 = 208 hours/month.
            hourly_cost = rate / Decimal("208")

        else:
            hourly_cost = Decimal("0.00")

        self.employee_cost = hours * hourly_cost

        self.customer_charge = (
            Decimal(self.hours or 0)
            * (self.customer_hourly_rate_snapshot or Decimal("0.00"))
        )

        if self.is_special:
            self.customer_charge = self.special_fee

        if self.ownership == Ownership.COMPANY:
            self.customer_hourly_rate_snapshot = Decimal("0.00")
            self.customer_charge = Decimal("0.00")
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"is_special", "special_fee", "customer_charge", "employee_cost", "customer_hourly_rate_snapshot"}
        super().save(*args, **kwargs)

    @property
    def total_customer_charge(self):
        return self.customer_charge + self.additional_charges

    @property
    def total_company_cost(self):
        return self.employee_cost

    @property
    def gross_margin(self):
        return self.customer_charge - self.total_company_cost

    def __str__(self):
        return f"{self.employee} - {self.house} - {self.work_date}"


class Supplier(models.Model):
    name = models.CharField(max_length=200, unique=True)
    tax_number = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Supplier"
        verbose_name_plural = "Suppliers"

    def __str__(self):
        return self.name


def safe_invoice_filename_part(value):
    """
    Convert a name into a safe filename component.
    Handles Greek characters, spaces and unsafe symbols.
    """
    value = str(value or "").strip()

    value = unicodedata.normalize("NFKC", value)

    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", value)
    value = re.sub(r"\s+", "_", value)
    value = re.sub(r"_+", "_", value)

    return value.strip("._") or "UNKNOWN"




class Invoice(models.Model):
    """Supplier invoice recorded as a business expense."""

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="invoices",
    )

    ownership = models.CharField(max_length=10, choices=Ownership.choices, db_index=True, default=Ownership.CUSTOMER)

    house = models.ForeignKey(
        House,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
        help_text=(
            "Required for customer invoices; leave blank for company invoices."
        ),
    )

    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="invoices",
    )

    special_project = models.ForeignKey(
        "SpecialProject", on_delete=models.PROTECT, related_name="purchase_invoices",
        null=True, blank=True,
    )
    project_cost_type = models.CharField(
        max_length=20, blank=True,
        choices=[("materials", "Materials"), ("subcontractor", "Subcontractor"),
                 ("other", "Other direct cost")],
    )

    invoice_number = models.CharField(max_length=100)
    invoice_date = models.DateField()
    description = models.TextField(blank=True)

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=MONEY_VALIDATORS,
    )

    attachment = models.FileField(
        upload_to="invoices/%Y/%m/",
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-invoice_date"]

        constraints = [
            models.CheckConstraint(condition=(models.Q(ownership="company", house__isnull=True) | models.Q(ownership="customer", house__isnull=False)), name="invoice_ownership_house"),
            models.UniqueConstraint(
                fields=["supplier", "invoice_number"],
                name="unique_supplier_invoice_number",
            )
        ]

    def __str__(self):
        number = self.invoice_number or "No invoice number"
        return f"{self.supplier} - {number} - {self.amount}"

    def clean(self):
        super().clean()
        if self.special_project_id:
            project = self.special_project
            if project.billing_method == "fixed":
                self.ownership = Ownership.COMPANY
                self.house = None
            elif project.billing_method == "actual":
                self.ownership = Ownership.CUSTOMER
                self.house = project.house
            else:
                raise ValidationError({"special_project": "Invalid project billing method."})
            if not self.project_cost_type:
                self.project_cost_type = "materials"
        else:
            self.project_cost_type = ""
        validate_ownership(self)
        if self.pk:
            if VillaSharedCharge.objects.filter(invoice_id=self.pk, posted_at__isnull=False).exists():
                raise ValidationError("This invoice belongs to a posted shared charge. Correct it through the shared-charge workflow.")
            if self.company_payments.exclude(supplier_id=self.supplier_id).exists():
                raise ValidationError("Invoice supplier conflicts with existing supplier payments.")
            if self.customer_payments.exists() and (self.ownership != Ownership.CUSTOMER or not self.house_id or self.customer_payments.exclude(customer_id=self.house.customer_id).exists()):
                raise ValidationError("Invoice ownership or customer conflicts with existing payments.")

    def get_customer_name(self):
        if self.ownership == Ownership.COMPANY:
            return "COMPANY"
        if self.house_id and self.house.customer_id:
            return self.house.customer.name

        return "UNASSIGNED"

    def get_attachment_path(self, original_filename):
        extension = os.path.splitext(original_filename)[1].lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,16}", extension):
            extension = ""
        return f"invoices/{self.invoice_date:%Y/%m}/invoice_{self.pk}{extension}"

    @transaction.atomic
    def save(self, *args, **kwargs):
        self.clean()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {
                "ownership", "house", "special_project", "project_cost_type"
            }
        new_attachment = (
            self.attachment
            and not self.attachment._committed
        )

        old_attachment_name = None

        if self.pk:
            old_attachment_name = (
                type(self).objects
                .filter(pk=self.pk)
                .values_list("attachment", flat=True)
                .first()
            )

        if not new_attachment:
            return super().save(*args, **kwargs)

        uploaded_file = self.attachment.file
        original_filename = self.attachment.name

        # Save the database record first to obtain its ID.
        self.attachment = None
        super().save(*args, **kwargs)

        target_path = self.get_attachment_path(original_filename)

        saved_path = self.attachment.storage.save(
            target_path,
            uploaded_file,
            max_length=self._meta.get_field("attachment").max_length,
        )

        self.attachment.name = saved_path
        self.attachment._committed = True

        # Update only the attachment field.
        super().save(update_fields=["attachment"])

        # Delete the previous attachment after successful replacement.
        if old_attachment_name and old_attachment_name != saved_path:
            storage = self.attachment.storage
            transaction.on_commit(lambda: storage.delete(old_attachment_name), robust=True)


class DepartmentCost(models.Model):
    """Department expense not necessarily backed by a supplier invoice."""

    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, related_name="cost_entries"
    )

    house = models.ForeignKey(
        House,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="department_costs",
    )

    cost_date = models.DateField()
    description = models.CharField(max_length=250)

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=MONEY_VALIDATORS,
    )

    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-cost_date"]

    def __str__(self):
        return f"{self.department} - {self.description} - {self.amount}"




from decimal import Decimal
from django.db import models


class VillaFinancialSummary(models.Model):
    """Stored monthly and yearly financial summaries for each villa."""

    PERIOD_CHOICES = [
        ("monthly", "Monthly"),
        ("yearly", "Yearly"),
    ]

    house = models.ForeignKey(
        House,
        on_delete=models.CASCADE,
        related_name="financial_summaries",
    )

    period_type = models.CharField(
        max_length=10,
        choices=PERIOD_CHOICES,
    )

    period_start = models.DateField()

    # Revenue
    work_revenue = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    program_revenue = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    material_revenue = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00"),
    )

    # Costs
    employee_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    invoice_expenses = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    ika_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    gas_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    company_invoice_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    material_purchase_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    other_department_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    # Final totals
    total_revenue = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    total_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    gross_margin = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-period_start", "period_type"]

        constraints = [
            models.UniqueConstraint(
                fields=["house", "period_type", "period_start"],
                name="unique_villa_financial_period",
            )
        ]

        verbose_name = "Villa Financial Summary"
        verbose_name_plural = "Villa Financial Summaries"

    def calculate_totals(self):
        # Revenue includes work, programs and customer material sales.
        self.total_revenue = (
            self.work_revenue + self.program_revenue + self.material_revenue
        )

        # Costs exclude customer-reimbursed invoices.
        self.total_cost = (
            self.employee_cost + self.ika_cost + self.gas_cost + self.company_invoice_cost
            + self.material_purchase_cost + self.other_department_cost
        )

        # Operating profit after attributed costs; retain legacy field name.
        self.gross_margin = (
            self.total_revenue - self.total_cost
        )

    def save(self, *args, **kwargs):
        self.calculate_totals()
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.house.name} - "
            f"{self.get_period_type_display()} - "
            f"{self.period_start}"
        )




class DepartmentFinancialSummary(models.Model):
    """Monthly and yearly financial summaries for departments."""

    PERIOD_CHOICES = [
        ("monthly", "Monthly"),
        ("yearly", "Yearly"),
    ]

    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        related_name="financial_summaries",
    )

    # NULL means the total for the entire department.
    # A villa ID means the summary is for that department at that villa.
    house = models.ForeignKey(
        House,
        on_delete=models.CASCADE,
        related_name="department_financial_summaries",
        null=True,
        blank=True,
    )

    period_type = models.CharField(
        max_length=10,
        choices=PERIOD_CHOICES,
    )

    period_start = models.DateField()

    # Revenue
    work_revenue = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    program_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    # Costs
    employee_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    invoice_expenses = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    ika_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    gas_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    company_invoice_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    other_department_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    # Final totals
    total_revenue = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    total_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    gross_margin = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-period_start", "department"]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "department",
                    "house",
                    "period_type",
                    "period_start",
                ],
                condition=models.Q(house__isnull=False),
                name="unique_department_villa_period",
            ),
            models.UniqueConstraint(
                fields=[
                    "department",
                    "period_type",
                    "period_start",
                ],
                condition=models.Q(house__isnull=True),
                name="unique_department_total_period",
            ),
        ]

        verbose_name = "Department Financial Summary"
        verbose_name_plural = "Department Financial Summaries"

    def calculate_totals(self):
        # Revenue includes work and attributed monthly programs.
        self.total_revenue = self.work_revenue + self.program_revenue

        # Exclude customer invoice reimbursements from operating costs.
        self.total_cost = (self.employee_cost + self.ika_cost + self.gas_cost
                           + self.company_invoice_cost + self.other_department_cost)

        # Operating profit after attributed costs; retain legacy field name.
        self.gross_margin = self.total_revenue - self.total_cost

    def save(self, *args, **kwargs):
        self.calculate_totals()
        super().save(*args, **kwargs)

    def __str__(self):
        scope = self.house.name if self.house else "All Villas"

        return (
            f"{self.department.name} - {scope} - "
            f"{self.get_period_type_display()} - "
            f"{self.period_start}"
        )




class SupplierPayment(models.Model):
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="payments"
    )

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="company_payments")

    payment_date = models.DateField()

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    reference = models.CharField(
        max_length=160,
        blank=True
    )

    receipt = models.FileField(
        upload_to="supplier_receipts/%Y/%m/",
        blank=True,
        null=True,
        validators=[FileExtensionValidator(allowed_extensions=["pdf", "jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif"])],
        help_text="Upload a PDF or image of the payment receipt.",
    )
    notes = models.TextField(blank=True)

    def clean(self):
        super().clean()
        if self.invoice_id and self.invoice.supplier_id != self.supplier_id:
            raise ValidationError({"invoice": "Select an invoice belonging to this supplier."})
        if self.invoice_id and self.amount is not None:
            paid = type(self).objects.filter(invoice_id=self.invoice_id).exclude(pk=self.pk).aggregate(total=models.Sum("amount"))["total"] or Decimal("0")
            if self.amount > self.invoice.amount - paid:
                raise ValidationError({"amount": "Payment exceeds the outstanding invoice balance."})
        if self.invoice_id:
            self.reference = self.invoice.invoice_number

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.invoice_id:
                self.invoice = Invoice.objects.select_for_update().get(pk=self.invoice_id)
            self.full_clean()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"reference"}
            return super().save(*args, **kwargs)

    class Meta:
        ordering = ["-payment_date", "-id"]

    def __str__(self):
        return f"{self.supplier} - {self.amount} €"




class CustomerPayment(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="payments",
    )

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="customer_payments")

    payment_date = models.DateField()

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.01"))
        ],
    )

    reference = models.CharField(
        max_length=160,
        blank=True,
        help_text="Invoice number, or blank for a general payment.",
    )

    receipt = models.FileField(
        upload_to="customer_receipts/%Y/%m/",
        blank=True,
        null=True,
        validators=[FileExtensionValidator(allowed_extensions=["pdf", "jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif"])],
        help_text="Upload a PDF or image of the payment receipt.",
    )
    notes = models.TextField(blank=True)

    def clean(self):
        super().clean()
        if self.invoice_id and (self.invoice.ownership != Ownership.CUSTOMER or not self.invoice.house_id or self.invoice.house.customer_id != self.customer_id):
            raise ValidationError({"invoice": "Select an invoice belonging to this customer."})
        if self.invoice_id and self.amount is not None:
            paid = type(self).objects.filter(invoice_id=self.invoice_id).exclude(pk=self.pk).aggregate(total=models.Sum("amount"))["total"] or Decimal("0")
            if self.amount > self.invoice.amount - paid:
                raise ValidationError({"amount": "Payment exceeds the outstanding invoice balance."})
        if self.invoice_id:
            self.reference = self.invoice.invoice_number

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.invoice_id:
                self.invoice = Invoice.objects.select_for_update().get(pk=self.invoice_id)
            self.full_clean()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"reference"}
            return super().save(*args, **kwargs)

    class Meta:
        ordering = ["-payment_date", "-id"]

    def __str__(self):
        return f"{self.customer} - {self.amount} €"




class HouseInspection(models.Model):
    CONDITION_CHOICES = [
        ("good", "Good"),
        ("attention", "Needs Attention"),
        ("urgent", "Urgent Issue"),
    ]

    house = models.ForeignKey(
        House,
        on_delete=models.CASCADE,
        related_name="house_inspections",
    )

    inspection_date = models.DateTimeField()

    checked_by = models.CharField(
        max_length=150
    )

    condition = models.CharField(
        max_length=20,
        choices=CONDITION_CHOICES,
    )

    notes = models.TextField(blank=True)
    photo = models.ImageField(upload_to="checks/%Y/%m/", blank=True, max_length=500)

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    reviewed_at = models.DateTimeField(null=True, blank=True, editable=False)
    reviewed_by = models.CharField(max_length=150, blank=True, default="", editable=False)

    class Meta:
        ordering = ["-inspection_date", "-id"]
        verbose_name = "House Inspection"
        verbose_name_plural = "House Inspections"

    def __str__(self):
        return (
            f"{self.house.name} - "
            f"{self.inspection_date:%d/%m/%Y}"
        )


from datetime import timedelta
from django.core.validators import MinValueValidator
from django.utils import timezone


class ImportantJobReminder(models.Model):

    class Importance(models.TextChoices):
        NORMAL = "normal", "Normal"
        IMPORTANT = "important", "Important"
        URGENT = "urgent", "Urgent"
        CRITICAL = "critical", "Critical"
        OVERDUE = "overdue", "Overdue"
        COMPLETED = "completed", "Completed"

    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="important_job_reminders",
    )

    description = models.TextField()

    deadline = models.DateField(
        db_index=True,
    )

    procedure_days = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        verbose_name="Procedure duration (days)",
    )

    completed = models.BooleanField(
        default=False,
        db_index=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
    )

    last_notification_level = models.CharField(
        max_length=20,
        blank=True,
        default="",
        editable=False,
    )

    last_notification_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = ["deadline", "id"]
        verbose_name = "Important Job Reminder"
        verbose_name_plural = "Important Job Reminders"

    def __str__(self):
        return f"{self.customer} - {self.deadline}"

    @property
    def days_remaining(self):
        if self.deadline is None:
            return None
        return (
            self.deadline - timezone.localdate()
        ).days

    @property
    def notification_days(self):
        return (self.procedure_days or 0) * 1.5

    @property
    def recommended_start_date(self):
        if self.deadline is None or not self.procedure_days:
            return None
        return self.deadline - timedelta(
            days=int(self.notification_days)
        )

    @property
    def latest_start_date(self):
        if self.deadline is None or not self.procedure_days:
            return None
        return self.deadline - timedelta(
            days=self.procedure_days
        )

    @property
    def spare_days(self):
        if self.days_remaining is None or not self.procedure_days:
            return None
        return self.days_remaining - self.procedure_days

    @property
    def is_overdue(self):
        return (
            not self.completed
            and self.days_remaining is not None
            and self.days_remaining < 0
        )

    @property
    def importance(self):

        if self.completed:
            return self.Importance.COMPLETED

        if self.deadline is None or not self.procedure_days:
            return self.Importance.NORMAL

        remaining = self.days_remaining
        duration = self.procedure_days

        if remaining < 0:
            return self.Importance.OVERDUE

        if remaining < duration:
            return self.Importance.CRITICAL

        if remaining == duration:
            return self.Importance.URGENT

        if remaining <= self.notification_days:
            return self.Importance.IMPORTANT

        return self.Importance.NORMAL

    @property
    def email_required(self):
        return (
            not self.completed
            and self.days_remaining is not None
            and bool(self.procedure_days)
            and self.days_remaining <= self.notification_days
        )

    @property
    def importance_score(self):

        scores = {
            self.Importance.COMPLETED: 0,
            self.Importance.NORMAL: 1,
            self.Importance.IMPORTANT: 2,
            self.Importance.URGENT: 3,
            self.Importance.CRITICAL: 4,
            self.Importance.OVERDUE: 5,
        }

        return scores[self.importance]

    def save(self, *args, **kwargs):

        previous = None

        if self.pk:
            previous = (
                type(self).objects
                .filter(pk=self.pk)
                .first()
            )

        if self.completed:

            if not self.completed_at:
                self.completed_at = timezone.now()

        else:

            self.completed_at = None

            # Reset notifications if the job is reopened
            # or its schedule changes.
            if previous and (
                previous.completed
                or previous.deadline != self.deadline
                or previous.procedure_days != self.procedure_days
            ):
                self.last_notification_level = ""
                self.last_notification_at = None

        update_fields = kwargs.get("update_fields")

        if update_fields is not None:
            kwargs["update_fields"] = set(
                update_fields
            ) | {
                "completed_at",
                "last_notification_level",
                "last_notification_at",
                "updated_at",
            }

        super().save(*args, **kwargs)



class GroupedWorkEntry(WorkEntry):
    class Meta:
        proxy = True
        ordering = ["work_date", "house__name", "pk"]
        verbose_name = "Grouped work entry"
        verbose_name_plural = "Grouped work entries"


class StorageProduct(models.Model):
    class Category(models.TextChoices):
        PAPER = 'paper', 'Χαρτικά'
        CLEANING = 'cleaning', 'Καθαριστικά γενικής χρήσης'
        DISINFECTANT = 'disinfectant', 'Απολυμαντικά'
        LAUNDRY = 'laundry', 'Απορρυπαντικά πλυντηρίου'
        HYGIENE = 'hygiene', 'Είδη προσωπικής υγιεινής'
        BAGS = 'bags', 'Σακούλες απορριμμάτων'
        ACCESSORIES = 'accessories', 'Αναλώσιμα καθαρισμού'
        EQUIPMENT = 'equipment', 'Εξοπλισμός καθαρισμού'
        POOL = 'pool', 'Χημικά πισίνας'
        POOL_EQUIPMENT = 'pool_equipment', 'Εξοπλισμός πισίνας'
        GARDEN = 'garden', 'Είδη κήπου'
        MAINTENANCE = 'maintenance', 'Υλικά συντήρησης'
        OTHER = 'other', 'Λοιπά'

    class Unit(models.TextChoices):
        PIECE = 'piece', 'Τεμάχιο'
        ROLL = 'roll', 'Ρολό'
        PACK = 'pack', 'Συσκευασία'
        BOX = 'box', 'Κιβώτιο'
        BOTTLE = 'bottle', 'Φιάλη'
        KG = 'kg', 'Κιλό'
        LITRE = 'litre', 'Λίτρο'
        PAIR = 'pair', 'Ζεύγος'
        SET = 'set', 'Σετ'

    name = models.CharField(max_length=200, unique=True)
    category = models.CharField(max_length=30, choices=Category.choices)
    unit = models.CharField(max_length=12, choices=Unit.choices)
    brand = models.CharField(max_length=100, blank=True)
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.PROTECT)
    supplier_code = models.CharField(max_length=100, blank=True, db_index=True)
    package_size = models.DecimalField(max_digits=12, decimal_places=3, default=1, validators=[MinValueValidator(Decimal('0.001'))])
    minimum_stock = models.DecimalField(max_digits=12, decimal_places=3, default=0, validators=MONEY_VALIDATORS)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['category', 'name']
        constraints = [models.CheckConstraint(condition=models.Q(package_size__gt=0, minimum_stock__gte=0), name='storage_product_valid_quantities')]

    def __str__(self):
        return self.name

    @property
    def current_stock(self):
        if not self.pk:
            return Decimal("0")
        received = sum((r.quantity * r.units_per_package for r in self.storagereceipt_set.all()), Decimal('0'))
        return received + sum((m.signed_quantity for m in self.storagemovement_set.all()), Decimal('0'))


from django.utils.timezone import localdate


class StorageReceipt(models.Model):
    product = models.ForeignKey(StorageProduct, on_delete=models.PROTECT)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, null=True, blank=True)
    opening_stock = models.BooleanField(default=False)
    delivery_date = models.DateField(default=localdate)
    quantity = models.DecimalField(max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    units_per_package = models.DecimalField(max_digits=12, decimal_places=3, default=1, validators=[MinValueValidator(Decimal('0.001'))])
    net_unit_price = models.DecimalField(max_digits=14, decimal_places=4, validators=MONEY_VALIDATORS)
    vat = models.PositiveSmallIntegerField(choices=[(0,'0%'),(6,'6%'),(13,'13%'),(24,'24%')], default=24)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=MONEY_VALIDATORS, help_text='Total net discount in euros for this line')
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-delivery_date', '-pk']
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0, units_per_package__gt=0, net_unit_price__gte=0, discount__gte=0), name='storage_receipt_valid_values'), models.UniqueConstraint(fields=['invoice','product'], condition=models.Q(invoice__isnull=False), name='storage_invoice_product_once')]

    @property
    def net_total(self):
        return (self.quantity * self.net_unit_price - self.discount).quantize(Decimal('0.01'))

    def clean(self):
        super().clean()
        if self.opening_stock:
            if self.invoice_id or self.supplier_id:
                raise ValidationError('Opening stock must not reference an invoice or supplier.')
        elif not self.supplier_id:
            raise ValidationError('Select the supplier for purchased stock.')
        if self.invoice_id and self.invoice.supplier_id != self.supplier_id:
            raise ValidationError({'invoice':'Invoice belongs to a different supplier.'})
        if self.quantity is not None and self.net_unit_price is not None and self.discount is not None and self.discount > self.quantity * self.net_unit_price:
            raise ValidationError({'discount':'Discount exceeds line value.'})

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('Posted receipts are immutable. Use a stock correction.')
        with transaction.atomic():
            StorageProduct.objects.select_for_update().get(pk=self.product_id)
            self.full_clean()
            return super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.product} +{self.quantity * self.units_per_package}'


class StorageMovement(models.Model):
    class Kind(models.TextChoices):
        ISSUE = 'issue', 'Outgoing'
        RETURN = 'return', 'Return'
        ADD = 'add', 'Positive correction'
        REMOVE = 'remove', 'Negative correction'

    product = models.ForeignKey(StorageProduct, on_delete=models.PROTECT)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True)
    house = models.ForeignKey(House, on_delete=models.PROTECT, null=True, blank=True, verbose_name='Villa (blank for company)')
    movement_type = models.CharField(max_length=10, choices=Kind.choices)
    quantity = models.DecimalField(max_digits=12, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    purchase_unit_cost = models.DecimalField(max_digits=18, decimal_places=8, null=True, blank=True, editable=False)
    selling_price = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True, validators=MONEY_VALIDATORS)
    movement_date = models.DateField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-movement_date', '-created_at', '-pk']
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name='storage_movement_positive_quantity')]

    @property
    def signed_quantity(self):
        return -self.quantity if self.movement_type in (self.Kind.ISSUE, self.Kind.REMOVE) else self.quantity

    def clean(self):
        super().clean()
        if self.movement_date and self.movement_date > localdate():
            raise ValidationError({"movement_date": "Movement date cannot be in the future."})
        if self.movement_type in (self.Kind.ISSUE, self.Kind.RETURN) and not self.employee_id:
            raise ValidationError({'employee':'Select an employee.'})
        if self.movement_type in (self.Kind.ADD, self.Kind.REMOVE) and not self.notes.strip():
            raise ValidationError({'notes':'Explain the correction.'})
        if self.product_id and self.quantity is not None and not self.pk and self.product.current_stock + self.signed_quantity < 0:
            raise ValidationError({'quantity':'Insufficient stock.'})

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('Posted movements are immutable. Use a stock correction.')
        with transaction.atomic():
            self.product = StorageProduct.objects.select_for_update().get(pk=self.product_id)
            if self.movement_date is None:
                self.movement_date = localdate()
            if self.movement_type == self.Kind.ISSUE:
                from .material_billing import average_purchase_cost
                self.purchase_unit_cost = average_purchase_cost(self.product_id, self.movement_date)
                # Internal consumption is not a customer sale.
                if (self.selling_price is None and self.house_id
                        and self.house.customer_id and not self.house.is_company_property):
                    if self.purchase_unit_cost is None:
                        raise ValidationError({'selling_price': 'No purchase cost recorded for this date. Enter a selling price.'})
                    from decimal import ROUND_HALF_UP
                    self.selling_price = self.purchase_unit_cost.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)
            self.full_clean()
            return super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.product} {self.signed_quantity:+}'


# Additional evidence for a visit. Existing single-photo fields remain intact.
class VisitAttachment(models.Model):
    inspection = models.ForeignKey(HouseInspection, null=True, blank=True, on_delete=models.CASCADE, related_name="attachments")
    water_reading = models.ForeignKey(HouseWaterReading, null=True, blank=True, on_delete=models.CASCADE, related_name="attachments")
    tank_reading = models.ForeignKey(HouseWaterTankReading, null=True, blank=True, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="checks/attachments/%Y/%m/", max_length=255, validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp", "heic", "heif", "mp4", "mov", "webm"])])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(
            condition=(
                models.Q(inspection__isnull=False, water_reading__isnull=True, tank_reading__isnull=True)
                | models.Q(inspection__isnull=True, water_reading__isnull=False, tank_reading__isnull=True)
                | models.Q(inspection__isnull=True, water_reading__isnull=True, tank_reading__isnull=False)
            ), name="visit_attachment_exactly_one_parent"
        )]

    def clean(self):
        super().clean()
        if sum(value is not None for value in (self.inspection_id, self.water_reading_id, self.tank_reading_id)) != 1:
            raise ValidationError("An attachment must belong to exactly one visit record.")
        if self.file:
            extension = os.path.splitext(self.file.name)[1].lower()
            limit = 50 if extension in {".mp4", ".mov", ".webm"} else 10
            if self.file.size > limit * 1024 * 1024:
                raise ValidationError({"file": f"File exceeds the {limit} MiB limit."})

    def __str__(self):
        return os.path.basename(self.file.name)


class PendingFinancialRefresh(models.Model):
    # Append-only requests: a concurrent save cannot be erased by a running refresh.
    period = models.DateField(null=True, blank=True)
    house_key = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]




class SpecialProject(models.Model):
    """Independent customer project; quotation data only until billing integration."""

    WORK_TYPE = "Construction Work"

    class BillingMethod(models.TextChoices):
        FIXED = 'fixed', 'Fixed-price offer'
        ACTUAL = 'actual', 'Actual hours and materials'

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        SENT = 'sent', 'Offer sent'
        ACCEPTED = 'accepted', 'Accepted'
        IN_PROGRESS = 'in_progress', 'In progress'
        COMPLETED = 'completed', 'Completed'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'

    house = models.ForeignKey(House, on_delete=models.PROTECT, related_name='special_projects',
        limit_choices_to={'is_company_property': False, 'customer__isnull': False})
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    billing_method = models.CharField(max_length=10, choices=BillingMethod.choices, default=BillingMethod.FIXED)
    offer_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
        validators=MONEY_VALIDATORS, help_text='Excluding VAT. Not posted to customer balances in Stage 1.')
    hourly_charge = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
        validators=MONEY_VALIDATORS, help_text='Customer charge per employee hour, excluding VAT.')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    start_date = models.DateField(null=True, blank=True)
    expected_completion_date = models.DateField(null=True, blank=True)
    completion_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'Special Project'
        verbose_name_plural = 'Special Projects & Offers'

    @property
    def project_number(self):
        return f'SP-{self.pk:06d}' if self.pk else 'Assigned on save'

    def clean(self):
        super().clean()
        errors = {}
        if self.pk and self.purchase_invoices.exists():
            previous = type(self).objects.filter(pk=self.pk).values("house_id", "billing_method").first()
            if previous:
                if previous["house_id"] != self.house_id:
                    errors["house"] = "Cannot change the villa after linking purchase invoices."
                if previous["billing_method"] != self.billing_method:
                    errors["billing_method"] = "Cannot change billing method after linking purchase invoices."
        if self.house_id and (self.house.is_company_property or not self.house.customer_id):
            errors['house'] = 'Select a customer villa.'
        if self.billing_method == self.BillingMethod.FIXED:
            if self.offer_amount is None:
                errors['offer_amount'] = 'Enter the fixed-price offer amount.'
            if self.hourly_charge is not None:
                errors['hourly_charge'] = 'Leave hourly charge blank for fixed-price projects.'
        elif self.billing_method == self.BillingMethod.ACTUAL:
            if self.hourly_charge is None:
                errors['hourly_charge'] = 'Enter the customer charge per employee hour.'
            if self.offer_amount is not None:
                errors['offer_amount'] = 'Leave offer amount blank for hours and materials projects.'
        for field in ('expected_completion_date', 'completion_date'):
            value = getattr(self, field)
            if self.start_date and value and value < self.start_date:
                errors[field] = 'Date cannot precede the start date.'
        if self.status == self.Status.COMPLETED and not self.completion_date:
            errors['completion_date'] = 'Enter the actual completion date.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f'{self.project_number} - {self.title}'


class ExtraCheck(models.Model):
    """One customer visit, one flat fee, potentially several employee work entries."""

    house = models.ForeignKey(
        House, on_delete=models.PROTECT, related_name="extra_checks",
        limit_choices_to={"is_company_property": False, "customer__isnull": False},
    )
    check_date = models.DateField(db_index=True)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    flat_fee = models.DecimalField(
        max_digits=10, decimal_places=2, validators=MONEY_VALIDATORS,
        help_text="Total customer charge for this visit, including zero; not per employee.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-check_date", "-pk"]
        verbose_name = "Extra Check"
        verbose_name_plural = "Extra Checks"
        constraints = [models.CheckConstraint(condition=models.Q(flat_fee__gte=0), name="extra_check_nonnegative_fee")]

    def clean(self):
        super().clean()
        if self.house_id and (self.house.is_company_property or not self.house.customer_id):
            raise ValidationError({"house": "Select a customer villa."})
        if not self.title.strip():
            raise ValidationError({"title": "Enter the check title."})
        if self.pk and self.work_entries.exists():
            previous = type(self).objects.get(pk=self.pk)
            if previous.house_id != self.house_id:
                raise ValidationError({"house": "The villa cannot change after work is recorded."})

    @transaction.atomic
    def save(self, *args, **kwargs):
        previous = type(self).objects.select_for_update().get(pk=self.pk) if self.pk else None
        self.full_clean()
        super().save(*args, **kwargs)
        update_fields = kwargs.get("update_fields")
        if (previous and previous.check_date != self.check_date
                and (update_fields is None or "check_date" in update_fields)):
            # Keep historical pay and charge snapshots unchanged. ExtraCheck signals
            # queue both the previous and new financial periods in this transaction.
            self.work_entries.update(work_date=self.check_date)

    def __str__(self):
        return f"{self.house} - {self.check_date} - {self.title}"


from uuid import uuid4
from django.conf import settings


# Pending documents are deliberately separate from registered financial invoices.
def pending_invoice_upload_path(instance, filename):
    from uuid import uuid4
    extension = os.path.splitext(filename)[1].lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", extension):
        extension = ""
    return f"invoice_inbox/{uuid4().hex}{extension}"


class PendingInvoice(models.Model):
    class Source(models.TextChoices):
        SCAN = "scan", "Scanner"
        UPLOAD = "upload", "Upload"

    class OCRStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready for review"
        FAILED = "failed", "Manual review required"

    source = models.CharField(max_length=10, choices=Source.choices)
    attachment = models.FileField(upload_to=pending_invoice_upload_path, max_length=255)
    original_filename = models.CharField(max_length=255, blank=True)
    upload_key = models.UUIDField(unique=True, editable=False, default=uuid4)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="pending_invoice_uploads",
    )
    ocr_status = models.CharField(max_length=10, choices=OCRStatus.choices,
                                  default=OCRStatus.PENDING)
    suggested_supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="pending_invoice_suggestions",
    )
    suggested_supplier_name = models.CharField(max_length=200, blank=True)
    suggested_tax_number = models.CharField(max_length=50, blank=True)
    suggested_invoice_number = models.CharField(max_length=100, blank=True)
    suggested_invoice_date = models.DateField(null=True, blank=True)
    suggested_amount = models.DecimalField(max_digits=12, decimal_places=2,
                                           null=True, blank=True, validators=MONEY_VALIDATORS)
    review_notes = models.TextField(blank=True)
    registered_invoice = models.OneToOneField(
        Invoice, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="inbox_source",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True, editable=False)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="confirmed_invoice_uploads",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["confirmed_at", "created_at"], name="pending_invoice_queue_idx")]

    def __str__(self):
        return f"Invoice inbox #{self.pk} - {self.get_source_display()}"



class EmployeeAttendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = 'present', 'Present'
        ABSENT = 'absent', 'Absent'
        LEAVE = 'leave', 'Annual leave'
        SICK = 'sick', 'Sick leave'
        OFF = 'off', 'Day off'

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='attendance_records')
    date = models.DateField(db_index=True)
    salary_type = models.CharField(max_length=20, choices=Employee.SALARY_TYPES, editable=False)
    status = models.CharField(max_length=12, choices=Status.choices)
    hours = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', 'employee__last_name', 'employee__first_name']
        constraints = [models.UniqueConstraint(fields=['employee', 'date'], name='unique_employee_attendance_date')]

    def clean(self):
        super().clean()
        if not self.salary_type and self.employee_id:
            self.salary_type = self.employee.salary_type
        if self.salary_type == 'hourly':
            if self.status == self.Status.PRESENT:
                if self.hours is None or not Decimal('0') < self.hours <= Decimal('24'):
                    raise ValidationError({'hours': 'Enter working hours greater than zero and at most 24.'})
            elif self.hours not in (None, Decimal('0')):
                raise ValidationError({'hours': 'Non-working days cannot have working hours.'})
        elif self.hours is not None:
            raise ValidationError({'hours': 'Daily and monthly employees use attendance status only.'})

    def save(self, *args, **kwargs):
        if not self.salary_type and self.employee_id:
            self.salary_type = self.employee.salary_type
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.employee} - {self.date} - {self.get_status_display()}'


# -----------------------------------------------------------------------------
# VILLA GROUPS AND COMPLEXES (shared expenses / κοινόχρηστα)
# These are allocation templates only; they do not create any financial entries.
# -----------------------------------------------------------------------------
from django.core.validators import MaxValueValidator


VILLA_GROUP_SHARE_TOTAL = Decimal("1000")
VILLA_GROUP_SHARE_VALIDATORS = [
    MinValueValidator(Decimal("0")),
    MaxValueValidator(VILLA_GROUP_SHARE_TOTAL),
]


class VillaGroup(models.Model):
    class Kind(models.TextChoices):
        PLOT = "plot", "Land plot"
        COMPLEX = "complex", "Whole complex"
        CUSTOM = "custom", "Custom group"

    class AllocationMethod(models.TextChoices):
        DIRECT = "direct", "Villa ownership shares"
        BY_PLOT = "by_plot", "Plot shares, then villa shares"

    name = models.CharField(
        max_length=200,
        unique=True,
        help_text="Use a descriptive name, e.g. Mediterra - Plot 1 / Ammos.",
    )
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.PLOT)
    allocation_method = models.CharField(
        max_length=12,
        choices=AllocationMethod.choices,
        default=AllocationMethod.DIRECT,
        help_text="For a whole complex, enter complex-wide villa shares or split by plots first.",
    )
    houses = models.ManyToManyField(
        House,
        through="VillaGroupMember",
        related_name="villa_groups",
        blank=True,
    )
    plots = models.ManyToManyField(
        "self",
        through="VillaGroupPlot",
        through_fields=("complex_group", "plot_group"),
        symmetrical=False,
        related_name="parent_complexes",
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Villa group"
        verbose_name_plural = "Villa groups"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(allocation_method="direct", kind__in=["plot", "complex", "custom"])
                    | models.Q(kind="complex", allocation_method="by_plot")
                ),
                name="villa_group_valid_kind_method",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.allocation_method == self.AllocationMethod.BY_PLOT and self.kind != self.Kind.COMPLEX:
            raise ValidationError({"allocation_method": "Only a whole complex may allocate by plot."})
        if self.pk:
            if self.kind != self.Kind.COMPLEX and self.plot_links.exists():
                raise ValidationError({"kind": "Remove the linked plots before changing this group type."})
            if self.kind != self.Kind.PLOT and self.complex_links.exists():
                raise ValidationError({"kind": "This group belongs to a complex and must remain a land plot."})
            if self.allocation_method == self.AllocationMethod.BY_PLOT and self.members.exists():
                raise ValidationError({
                    "allocation_method": "Remove direct villa members before switching to allocation by plot."
                })

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def get_houses(self):
        """Return unique villas, including all villas of linked plots."""
        if not self.pk:
            return House.objects.none()
        return House.objects.filter(
            models.Q(villa_group_memberships__group_id=self.pk)
            | models.Q(villa_group_memberships__group__complex_links__complex_group_id=self.pk)
        ).distinct().order_by("name", "pk")

    def _direct_ownership_weights(self):
        """Validate complete direct shares and return house ID -> fractional weight."""
        if self.allocation_method != self.AllocationMethod.DIRECT:
            raise ValidationError("This group does not use direct villa shares.")
        members = list(self.members.select_related("house"))
        if not members:
            raise ValidationError(f"{self.name}: add villa members and their ownership shares.")
        expected_ids = set(self.get_houses().values_list("pk", flat=True))
        if {member.house_id for member in members} != expected_ids:
            raise ValidationError(
                f"{self.name}: enter direct ownership shares for every villa in the linked plots."
            )
        for member in members:
            if member.house.is_company_property or not member.house.customer_id:
                raise ValidationError(f"{self.name}: {member.house} is not a customer villa.")
            if member.ownership_share is None:
                raise ValidationError(f"{self.name}: missing ownership share for {member.house}.")
            if not Decimal("0") <= member.ownership_share <= VILLA_GROUP_SHARE_TOTAL:
                raise ValidationError(f"{self.name}: invalid ownership share for {member.house}.")
        total = sum((member.ownership_share for member in members), Decimal("0"))
        if total != VILLA_GROUP_SHARE_TOTAL:
            raise ValidationError(f"{self.name}: ownership shares must total 1000 (currently {total}).")
        return {
            member.house_id: member.ownership_share / VILLA_GROUP_SHARE_TOTAL
            for member in members
        }

    def get_ownership_weights(self):
        """
        Return validated house ID -> Decimal fraction of the full shared charge.
        Incomplete templates are allowed in the admin but rejected here.
        This method does not post charges or round money.
        """
        if not self.pk or not self.is_active:
            raise ValidationError("Select a saved, active villa group.")
        if self.allocation_method == self.AllocationMethod.DIRECT:
            return self._direct_ownership_weights()
        if self.kind != self.Kind.COMPLEX or self.members.exists():
            raise ValidationError("Plot-based allocation requires a complex with no direct villa members.")

        links = list(self.plot_links.select_related("plot_group"))
        if not links:
            raise ValidationError(f"{self.name}: add the land plots first.")
        weights = {}
        for link in links:
            plot = link.plot_group
            if plot.kind != self.Kind.PLOT or not plot.is_active:
                raise ValidationError(f"{self.name}: {plot} must be an active land plot.")
            if link.ownership_share is None:
                raise ValidationError(f"{self.name}: missing complex ownership share for {plot}.")
            if not Decimal("0") <= link.ownership_share <= VILLA_GROUP_SHARE_TOTAL:
                raise ValidationError(f"{self.name}: invalid complex ownership share for {plot}.")

        total = sum((link.ownership_share for link in links), Decimal("0"))
        if total != VILLA_GROUP_SHARE_TOTAL:
            raise ValidationError(f"{self.name}: plot shares must total 1000 (currently {total}).")

        for link in links:
            plot_weights = link.plot_group._direct_ownership_weights()
            factor = link.ownership_share / VILLA_GROUP_SHARE_TOTAL
            for house_id, weight in plot_weights.items():
                if house_id in weights:
                    raise ValidationError(
                        f"{self.name}: a villa belongs to more than one linked plot. "
                        "Correct the plot memberships before charging."
                    )
                weights[house_id] = factor * weight
        return weights


class VillaGroupMember(models.Model):
    group = models.ForeignKey(VillaGroup, on_delete=models.CASCADE, related_name="members")
    house = models.ForeignKey(House, on_delete=models.PROTECT, related_name="villa_group_memberships")
    ownership_share = models.DecimalField(
        "Ownership share (χιλιοστά)",
        max_digits=7,
        decimal_places=3,
        null=True,
        blank=True,
        validators=VILLA_GROUP_SHARE_VALIDATORS,
        help_text="Share out of 1000, e.g. 166 = 16.6%. Leave blank if not yet known; zero is an explicit zero share.",
    )

    class Meta:
        ordering = ["house__name", "house_id"]
        verbose_name = "Villa group member"
        verbose_name_plural = "Villa group members"
        constraints = [
            models.UniqueConstraint(fields=["group", "house"], name="villa_group_member_unique"),
            models.CheckConstraint(
                condition=(
                    models.Q(ownership_share__isnull=True)
                    | models.Q(ownership_share__gte=0, ownership_share__lte=1000)
                ),
                name="villa_group_member_share_range",
            ),
        ]

    def clean(self):
        super().clean()
        if self.group_id and self.group.allocation_method == VillaGroup.AllocationMethod.BY_PLOT:
            raise ValidationError({"group": "Add villas to the land plots, not directly to this complex."})
        if self.house_id and (self.house.is_company_property or not self.house.customer_id):
            raise ValidationError({"house": "Select a customer villa."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.group} - {self.house}"


class VillaGroupPlot(models.Model):
    complex_group = models.ForeignKey(
        VillaGroup,
        on_delete=models.CASCADE,
        related_name="plot_links",
        limit_choices_to={"kind": "complex"},
    )
    plot_group = models.ForeignKey(
        VillaGroup,
        on_delete=models.PROTECT,
        related_name="complex_links",
        limit_choices_to={"kind": "plot"},
    )
    ownership_share = models.DecimalField(
        "Plot share (χιλιοστά)",
        max_digits=7,
        decimal_places=3,
        null=True,
        blank=True,
        validators=VILLA_GROUP_SHARE_VALIDATORS,
        help_text="This plot's share out of 1000 of the whole complex. Used only for allocation by plot.",
    )

    class Meta:
        ordering = ["plot_group__name", "plot_group_id"]
        verbose_name = "Complex plot"
        verbose_name_plural = "Complex plots"
        constraints = [
            models.UniqueConstraint(fields=["complex_group", "plot_group"], name="villa_group_plot_unique"),
            models.CheckConstraint(
                condition=~models.Q(complex_group=models.F("plot_group")),
                name="villa_group_plot_not_self",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(ownership_share__isnull=True)
                    | models.Q(ownership_share__gte=0, ownership_share__lte=1000)
                ),
                name="villa_group_plot_share_range",
            ),
        ]

    def clean(self):
        super().clean()
        if self.complex_group_id and self.complex_group.kind != VillaGroup.Kind.COMPLEX:
            raise ValidationError({"complex_group": "Select a whole complex."})
        if self.plot_group_id and self.plot_group.kind != VillaGroup.Kind.PLOT:
            raise ValidationError({"plot_group": "Select a land plot."})
        if self.complex_group_id and self.complex_group_id == self.plot_group_id:
            raise ValidationError({"plot_group": "A complex cannot contain itself."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.complex_group} - {self.plot_group}"


# -----------------------------------------------------------------------------
# SHARED CHARGE LEDGER
# The original source is recorded once using the existing company-side records.
# Only these immutable allocations generate customer-specific shared charges.
# -----------------------------------------------------------------------------

class VillaSharedCharge(models.Model):
    class Kind(models.TextChoices):
        INVOICE = "invoice", "Shared supplier invoice"
        WORK = "work", "Shared work"

    class Method(models.TextChoices):
        OWNERSHIP = "ownership", "Ownership shares"
        EQUAL = "equal", "Equal shares"
        CUSTOM = "custom", "Custom shares"

    group = models.ForeignKey(VillaGroup, on_delete=models.PROTECT, related_name="shared_charges")
    group_name_snapshot = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    method = models.CharField(max_length=12, choices=Method.choices)
    excluded_policy = models.CharField(
        max_length=12, blank=True,
        choices=[("redistribute", "Redistribute"), ("retain", "Retain original shares")],
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="villa_shared_charges")
    charge_date = models.DateField(db_index=True)
    description = models.TextField(blank=True)
    invoice = models.OneToOneField(
        Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="villa_shared_charge"
    )
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, validators=MONEY_VALIDATORS)
    unallocated_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"), validators=MONEY_VALIDATORS)
    basis_total = models.DecimalField(
        max_digits=24, decimal_places=12,
        validators=[MinValueValidator(Decimal("0.000000000001"))],
        help_text="Exact denominator for the saved allocation weights, including any retained share.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-charge_date", "-pk"]
        verbose_name = "Shared villa charge"
        verbose_name_plural = "Shared villa charges"
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(kind="invoice", invoice__isnull=False) | models.Q(kind="work", invoice__isnull=True)),
                name="villa_shared_charge_source_kind",
            ),
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0, unallocated_amount__gte=0,
                                   unallocated_amount__lte=models.F("total_amount"), basis_total__gt=0),
                name="villa_shared_charge_valid_totals",
            ),
        ]

    def __str__(self):
        return f"{self.group_name_snapshot} - {self.charge_date} - {self.total_amount}"

    def clean(self):
        super().clean()
        if self.kind == self.Kind.INVOICE:
            if not self.invoice_id:
                raise ValidationError({"invoice": "Link the original supplier invoice."})
            invoice = self.invoice
            if (invoice.ownership != Ownership.COMPANY or invoice.house_id or invoice.special_project_id
                    or invoice.department_id != self.department_id or invoice.invoice_date != self.charge_date
                    or invoice.amount != self.total_amount):
                raise ValidationError({"invoice": "The original invoice must be unassigned to a villa or project, and match the shared amount, department and date."})
        elif self.invoice_id:
            raise ValidationError({"invoice": "A shared work charge cannot have a supplier invoice."})
        if self.excluded_policy and self.method != self.Method.OWNERSHIP:
            raise ValidationError({"excluded_policy": "This policy applies only to ownership allocation."})
        if self.posted_at:
            if not self.pk:
                raise ValidationError("Save the draft and its allocations before posting.")
            totals = self.allocations.aggregate(
                amount=models.Sum("amount"), basis=models.Sum("basis_weight"),
                cost=models.Sum("employee_cost"),
            )
            if totals["amount"] is None or totals["amount"] + self.unallocated_amount != self.total_amount:
                raise ValidationError("The saved customer amounts do not balance.")
            if totals["basis"] is None or not Decimal("0") <= totals["basis"] <= self.basis_total:
                raise ValidationError("The saved allocation weights do not balance.")
            if self.excluded_policy != "retain" and totals["basis"] != self.basis_total:
                raise ValidationError("The full allocation basis must be assigned.")
            if self.excluded_policy != "retain" and self.unallocated_amount:
                raise ValidationError("The full charge must be distributed unless original shares are retained.")
            if self.kind == self.Kind.WORK:
                if not self.work_sources.exists():
                    raise ValidationError("Link the original employee work entries before posting.")
                wages = self.work_sources.aggregate(total=models.Sum("work_entry__employee_cost"))["total"] or Decimal("0")
                if not Decimal("0") <= (totals["cost"] or Decimal("0")) <= wages:
                    raise ValidationError("Allocated wages exceed the original employee cost.")
                if totals["basis"] == self.basis_total and totals["cost"] != wages:
                    raise ValidationError("Fully allocated work must distribute the full employee cost.")
            elif self.work_sources.exists() or totals["cost"]:
                raise ValidationError("An invoice charge cannot allocate employee wages.")

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk, posted_at__isnull=False).exists():
            raise ValidationError("A posted shared charge cannot be edited directly.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.posted_at:
            raise ValidationError("A posted shared charge cannot be deleted directly.")
        return super().delete(*args, **kwargs)


class VillaSharedAllocation(models.Model):
    charge = models.ForeignKey(VillaSharedCharge, on_delete=models.PROTECT, related_name="allocations")
    house = models.ForeignKey(House, on_delete=models.PROTECT, related_name="shared_charge_allocations")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="shared_charge_allocations")
    basis_weight = models.DecimalField(max_digits=24, decimal_places=12, validators=MONEY_VALIDATORS)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=MONEY_VALIDATORS)
    employee_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"), validators=MONEY_VALIDATORS)

    class Meta:
        ordering = ["house_id"]
        constraints = [
            models.UniqueConstraint(fields=["charge", "house"], name="villa_shared_allocation_unique"),
            models.CheckConstraint(
                condition=models.Q(basis_weight__gte=0, amount__gte=0, employee_cost__gte=0),
                name="villa_shared_allocation_positive",
            ),
        ]

    def clean(self):
        super().clean()
        if self.charge_id and self.charge.posted_at:
            raise ValidationError("A posted shared allocation cannot be edited.")
        if self.house_id and (self.house.is_company_property or self.house.customer_id != self.customer_id):
            raise ValidationError({"house": "Select a customer villa and its current customer."})
        if self.charge_id and self.basis_weight is not None and self.basis_weight > self.charge.basis_total:
            raise ValidationError({"basis_weight": "The share exceeds the full allocation basis."})
        if self.charge_id and self.charge.kind == VillaSharedCharge.Kind.INVOICE and self.employee_cost:
            raise ValidationError({"employee_cost": "Invoices cannot allocate employee wages."})

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk, charge__posted_at__isnull=False).exists():
            raise ValidationError("A posted shared allocation cannot be edited.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.charge.posted_at:
            raise ValidationError("A posted shared allocation cannot be deleted.")
        return super().delete(*args, **kwargs)


class VillaSharedWorkSource(models.Model):
    charge = models.ForeignKey(VillaSharedCharge, on_delete=models.PROTECT, related_name="work_sources")
    work_entry = models.OneToOneField(WorkEntry, on_delete=models.PROTECT, related_name="shared_villa_source")

    def clean(self):
        super().clean()
        if not self.charge_id or not self.work_entry_id:
            return
        charge = self.charge
        entry = self.work_entry
        if charge.posted_at:
            raise ValidationError("A posted shared work source cannot be edited.")
        if (charge.kind != VillaSharedCharge.Kind.WORK or entry.ownership != Ownership.COMPANY
                or entry.house_id or entry.special_project_id or entry.extra_check_id or entry.is_special
                or entry.work_date != charge.charge_date or entry.service.department_id != charge.department_id):
            raise ValidationError({"work_entry": "Use ordinary unassigned work in the same department and on the same date."})

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk, charge__posted_at__isnull=False).exists():
            raise ValidationError("A posted shared work source cannot be edited.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.charge.posted_at:
            raise ValidationError("A posted shared work source cannot be deleted.")
        return super().delete(*args, **kwargs)
