from collections import defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryFile
from shutil import copyfileobj
import logging
from botocore.exceptions import BotoCoreError, ClientError
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import HttpResponse, FileResponse
from django.utils import timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table,
    LongTable, TableStyle, Flowable, PageBreak,
)

from .models import (
    Customer, House, Employee, Department, Supplier,
    WorkEntry, VillaProgram, Invoice,
    CustomerPayment, SupplierPayment, Ownership, IKA, IkaGift, Company_Gas, DepartmentCost,
    HouseInspection, HouseWaterReading, HouseWaterTankReading,
    HouseWaterDelivery, HouseWaterBill, HouseElectricityBill,
)

from .customer_statement_export import _build_pdf, _display_date, _shared_work_activity_rows
from .material_billing import customer_movements, money as round_money
from .services import (monthly_employee_expenses, department_program_revenue, PROGRAM_DEPARTMENTS, get_month_dates,
                       shared_villa_allocations, _shared_split_cents)


ZERO = Decimal("0")
NAVY = colors.HexColor("#253B36")
GREEN = colors.HexColor("#557967")
GOLD = colors.HexColor("#B79A62")
LIGHT = colors.HexColor("#F2F5F1")
MUTED = colors.HexColor("#718078")


def amount(value):
    return Decimal(str(value or "0"))


def money(value):
    return f"{amount(value):,.2f} EUR"


def safe(value):
    import re
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(value))
    return value.strip(" ._")[:85] or "Unknown"


def month_of(value):
    return value.strftime("%Y-%m")


def register_fonts():
    regular = getattr(settings, "CUSTOMER_STATEMENT_FONT_PATH", None)
    bold = getattr(settings, "CUSTOMER_STATEMENT_BOLD_FONT_PATH", None)

    choices = [
        (
            regular,
            bold,
        ),
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ),
        (
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ),
    ]

    for normal_path, bold_path in choices:
        if (
            normal_path and bold_path
            and Path(normal_path).is_file()
            and Path(bold_path).is_file()
        ):
            if "BusinessRegular" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(
                    TTFont("BusinessRegular", str(normal_path))
                )
                pdfmetrics.registerFont(
                    TTFont("BusinessBold", str(bold_path))
                )
            return "BusinessRegular", "BusinessBold"

    raise RuntimeError(
        "No Unicode PDF font found. Set "
        "CUSTOMER_STATEMENT_FONT_PATH and "
        "CUSTOMER_STATEMENT_BOLD_FONT_PATH in settings.py."
    )


class RevenueBarChart(Flowable):
    def __init__(self, values, width=500, height=235):
        super().__init__()
        self.values = list(values)[-12:]
        self.width = width
        self.height = height

    def draw(self):
        canvas = self.canv
        normal, bold = register_fonts()

        left = 62
        bottom = 42
        top = self.height - 28
        plot_width = self.width - left - 12
        plot_height = top - bottom

        maximum = max(
            [float(v) for _, v in self.values] + [0.0]
        )
        maximum = maximum * 1.15 if maximum else 1

        canvas.setFont(bold, 10)
        canvas.setFillColor(NAVY)
        canvas.drawString(
            left, self.height - 14, "REVENUE BY MONTH (EUR)"
        )

        for tick in range(5):
            y = bottom + plot_height * tick / 4
            canvas.setStrokeColor(colors.HexColor("#DFE6E0"))
            canvas.line(left, y, self.width - 5, y)
            canvas.setFont(normal, 7)
            canvas.setFillColor(MUTED)
            canvas.drawRightString(
                left - 7, y - 3,
                f"{maximum * tick / 4:,.0f}"
            )

        if not self.values:
            canvas.setFont(normal, 10)
            canvas.drawCentredString(
                self.width / 2,
                self.height / 2,
                "No recorded revenue"
            )
            return

        step = plot_width / len(self.values)
        bar_width = min(30, step * 0.65)

        for index, (period, value) in enumerate(self.values):
            x = left + step * (index + 0.5)
            value = float(value)
            height = max(0, value / maximum * plot_height)

            canvas.setFillColor(
                GREEN if index % 2 == 0 else GOLD
            )
            canvas.roundRect(
                x - bar_width / 2,
                bottom,
                bar_width,
                height,
                3,
                stroke=0,
                fill=1,
            )

            canvas.setFillColor(NAVY)
            canvas.setFont(normal, 7)
            canvas.drawCentredString(
                x, bottom - 14, str(_display_date(period))
            )

            if value:
                canvas.setFont(normal, 6)
                canvas.drawCentredString(
                    x,
                    min(top + 4, bottom + height + 5),
                    f"{value:,.0f}",
                )


def create_pdf(title, subtitle, sections):
    normal, bold = register_fonts()
    output = BytesIO()

    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=48,
        bottomMargin=48,
        title=title,
    )

    title_style = ParagraphStyle(
        "BusinessTitle",
        fontName=bold,
        fontSize=21,
        leading=28,
        textColor=NAVY,
        spaceAfter=12,
    )

    heading_style = ParagraphStyle(
        "BusinessHeading",
        fontName=bold,
        fontSize=13,
        leading=18,
        textColor=NAVY,
        spaceBefore=16,
        spaceAfter=9,
    )

    body_style = ParagraphStyle(
        "BusinessBody",
        fontName=normal,
        fontSize=8.5,
        leading=13,
        textColor=NAVY,
        spaceAfter=8,
        wordWrap="CJK",
    )

    header_style = ParagraphStyle(
        "BusinessTableHeader",
        parent=body_style,
        fontName=bold,
        fontSize=7,
        leading=10,
        textColor=colors.white,
    )

    cell_style = ParagraphStyle(
        "BusinessTableCell",
        parent=body_style,
        fontSize=7,
        leading=10,
    )

    story = [
        Paragraph(escape(title), title_style),
        Paragraph(escape(subtitle), body_style),
        Spacer(1, 12),
    ]

    for kind, label, content in sections:
        if kind == "heading":
            story.append(
                Paragraph(escape(label), heading_style)
            )

        elif kind == "text":
            story.append(
                Paragraph(escape(str(content)), body_style)
            )

        elif kind == "chart":
            story.append(
                RevenueBarChart(content, document.width)
            )
            story.append(Spacer(1, 12))

        elif kind == "table":
            headers, rows = content
            rows = list(rows)

            if not headers:
                continue

            widths = [
                document.width / len(headers)
                for _ in headers
            ]

            matrix = [[
                Paragraph(escape(str(h)), header_style)
                for h in headers
            ]]

            for row in rows:
                matrix.append([
                    Paragraph(
                        escape(str(_display_date(value) if headers[index] in ("Date", "Month", "Period", "From", "To", "Work date", "Invoice date", "Payment date") else (value if value is not None else ""))),
                        cell_style,
                    )
                    for index, value in enumerate(row)
                ])

            if len(matrix) == 1:
                matrix.append([
                    Paragraph("No records", cell_style)
                ] + [
                    Paragraph("", cell_style)
                    for _ in headers[1:]
                ])

            table = LongTable(
                matrix,
                colWidths=widths,
                repeatRows=1,
            )

            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                 [colors.white, LIGHT]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))

            story.append(table)

        elif kind == "page":
            story.append(PageBreak())

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(normal, 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(
            40, 25,
            "PAROS KATOIKIA | CONFIDENTIAL MANAGEMENT REPORT"
        )
        canvas.drawRightString(
            A4[0] - 40, 25, f"Page {doc.page}"
        )
        canvas.restoreState()

    document.build(
        story,
        onFirstPage=footer,
        onLaterPages=footer,
    )

    return output.getvalue()


def pdf_table(archive, filename, headers, rows):
    rows = list(rows)

    archive.writestr(
        filename,
        create_pdf(
            filename.split("/")[-1].replace("_", " ").replace(".pdf", ""),
            f"{len(rows)} records | Generated {timezone.localdate():%d/%m/%Y}",
            [
                ("table", "", (headers, rows)),
            ],
        ),
    )


def add_attachment(archive, folder, invoice):
    if not invoice.attachment:
        return

    try:
        filename = Path(
            invoice.attachment.name.replace("\\", "/")
        ).name

        destination = (
            f"{folder}/{invoice.pk}_{safe(filename)}"
        )

        with invoice.attachment.open("rb") as source:
            with archive.open(destination, "w") as target:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    target.write(chunk)

    except (OSError, ValueError, FileNotFoundError):
        archive.writestr(
            f"{folder}/MISSING_{invoice.pk}.txt",
            f"Attachment unavailable for invoice {invoice.invoice_number}",
        )


def archive_file(archive, folder, field, stem):
    if not field:
        return
    suffix = Path(field.name.replace("\\", "/")).suffix.lower()
    suffix = suffix if suffix[1:].isalnum() and len(suffix) <= 12 else ""
    destination = f"{folder}/{stem}{suffix}"
    # Finish reading before creating a ZIP entry, so failed reads never
    # leave a truncated attachment masquerading as a successful download.
    try:
        with TemporaryFile() as temporary:
            with field.open("rb") as source:
                copyfileobj(source, temporary, 1024 * 1024)
            temporary.seek(0)
            with archive.open(destination, "w", force_zip64=True) as target:
                copyfileobj(temporary, target, 1024 * 1024)
    except (OSError, ValueError, BotoCoreError, ClientError):
        logging.getLogger(__name__).exception("Business export attachment failed: %s", field.name)
        archive.writestr(destination + ".MISSING.txt", "Attachment could not be retrieved from storage. Retry the export or contact your administrator.")


def archive_date(value):
    if hasattr(value, "hour") and timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime("%Y-%m-%d")


def add_customer_files(archive, folder, villas, invoices, today):
    villa_ids = [villa.pk for villa in villas]
    for subfolder in ("Invoices", "Checks/House_Checks", "Checks/Measurements"):
        archive.writestr(f"{folder}/{subfolder}/", b"")
    for invoice in invoices:
        stem = f"{safe(invoice.house.name)}_{archive_date(invoice.invoice_date)}_Invoice_{safe(invoice.invoice_number)}_{invoice.pk}"
        archive_file(archive, f"{folder}/Invoices", invoice.attachment, stem)
    for model, relation, date_field, activity, subfolder in (
        (HouseInspection, "house", "inspection_date", "HouseCheck", "House_Checks"),
        (HouseWaterReading, "house", "reading_date", "WaterMeter", "Measurements"),
        (HouseWaterTankReading, "tank__house", "reading_date", "WaterTank", "Measurements"),
    ):
        records = model.objects.filter(**{relation + "_id__in": villa_ids, date_field + "__date__lte": today}).select_related(relation).prefetch_related("attachments").order_by(date_field, "pk")
        for record in records.iterator(chunk_size=100):
            villa = record.tank.house if relation == "tank__house" else record.house
            fields = [record.photo] + [item.file for item in record.attachments.all()]
            seen = set()
            sequence = 0
            for field in fields:
                if not field or field.name in seen:
                    continue
                seen.add(field.name)
                sequence += 1
                stem = f"{safe(villa.name)}_{archive_date(getattr(record, date_field))}_{activity}_{record.pk}_{sequence:03d}"
                archive_file(archive, f"{folder}/Checks/{subfolder}", field, stem)
    for model, relation, activity in (
        (HouseWaterDelivery, "tank__house", "WaterDelivery"),
        (HouseWaterBill, "house", "WaterBill"),
        (HouseElectricityBill, "house", "ElectricityBill"),
    ):
        for record in model.objects.filter(**{relation + "_id__in": villa_ids}).select_related(relation).iterator(chunk_size=100):
            villa = record.tank.house if relation == "tank__house" else record.house
            day = record.delivery_date if relation == "tank__house" else (record.invoice_date or record.billing_to)
            if day > today:
                continue
            stem = f"{safe(villa.name)}_{archive_date(day)}_{activity}_{record.pk}"
            archive_file(archive, f"{folder}/Invoices", record.invoice_pdf, stem)


def program_months(program, today):
    start = program.start_date or timezone.localdate(program.house.created_at)
    if start > today:
        return []

    end = min(program.end_date or today, today)

    if end < start:
        return []

    year = start.year
    month = start.month
    result = []

    while (year, month) <= (end.year, end.month):
        result.append(f"{year:04d}-{month:02d}")
        month += 1

        if month > 12:
            year += 1
            month = 1

    return result


def _posted_shared_charges(today):
    from django.db.models import Prefetch
    from .models import VillaSharedCharge, VillaSharedAllocation, VillaSharedWorkSource
    return list(
        VillaSharedCharge.objects.filter(posted_at__isnull=False, charge_date__lte=today)
        .select_related("department", "invoice__supplier")
        .prefetch_related(
            Prefetch("allocations", queryset=VillaSharedAllocation.objects.select_related("house", "customer").order_by("house_id")),
            Prefetch("work_sources", queryset=VillaSharedWorkSource.objects.select_related("work_entry__service").order_by("pk")),
        )
        .order_by("charge_date", "pk")
    )


def _shared_source_maps(charges):
    """Keep actual supplier documents and employee work rows unique."""
    invoices, work_groups, employee_revenue = {}, {}, {}
    for charge in charges:
        if charge.kind == "invoice":
            invoices[charge.invoice_id] = charge
            continue
        sources = list(charge.work_sources.all())
        for source in sources:
            work_groups[source.work_entry_id] = charge.group_name_snapshot
        if not sources:
            continue
        billed = sum((amount(a.amount) for a in charge.allocations.all()), ZERO)
        weights = {source.work_entry_id: amount(source.work_entry.hours) for source in sources}
        if not sum(weights.values(), ZERO):
            weights = {key: Decimal("1") for key in weights}
        # Attribution is only for staff-level reporting, never an additional customer charge.
        employee_revenue.update(_shared_split_cents(billed, weights))
    return invoices, work_groups, employee_revenue


def _apply_shared_customer_line(allocation, customer_info, performance=None, department=None, months=None):
    """Attribute only the posted share to its frozen billed customer."""
    charge = allocation.charge
    value = amount(allocation.amount)
    if charge.kind == "invoice":
        customer_info["invoices"] += value
        return
    cost = amount(allocation.employee_cost)
    customer_info["work_revenue"] += value
    customer_info["employee_cost"] += cost
    period = month_of(charge.charge_date)
    if performance is not None:
        performance[period]["revenue"] += value
        performance[period]["cost"] += cost
    if department is not None:
        department[charge.department_id]["revenue"] += value
        department[charge.department_id]["cost"] += cost
    if months is not None:
        months[period] += value


def export_business_overview():
    today = timezone.localdate()

    customers = list(Customer.objects.all().order_by("name"))
    villas = list(
        House.objects.filter(is_company_property=False, customer__isnull=False).select_related("customer").order_by("name")
    )
    employees = list(
        Employee.objects.select_related("department").all()
    )
    suppliers = list(Supplier.objects.all().order_by("name"))
    departments = list(Department.objects.all().order_by("name"))

    works = list(
        WorkEntry.objects.filter(
            work_date__lte=today
        ).select_related(
            "house__customer",
            "employee",
            "service__department",
        ).order_by("work_date", "pk")
    )

    invoices = list(
        Invoice.objects.filter(
            invoice_date__lte=today
        ).select_related(
            "house__customer",
            "supplier",
            "department",
        ).order_by("invoice_date", "pk")
    )

    programs = list(
        VillaProgram.objects.select_related(
            "house__customer"
        ).filter(house__is_company_property=False, house__customer__isnull=False)
    )

    customer_payments = list(
        CustomerPayment.objects.filter(
            payment_date__lte=today
        ).select_related("customer", "invoice")
    )

    supplier_payments = list(
        SupplierPayment.objects.filter(
            payment_date__lte=today
        ).select_related("supplier", "invoice")
    )

    posted_charges = _posted_shared_charges(today)
    shared_invoices_by_id, shared_work_groups, shared_entry_revenue = _shared_source_maps(posted_charges)
    customer_shared_allocations = defaultdict(list)

    monthly = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )

    customer_data = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )
    supplier_data = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )
    employee_data = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )
    villa_data = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )
    department_data = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )
    service_data = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )

    department_performance = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: ZERO)))
    customer_works = defaultdict(list)
    customer_invoices = defaultdict(list)
    customer_programs = defaultdict(list)
    customer_payment_records = defaultdict(list)
    supplier_invoices = defaultdict(list)
    supplier_payment_records = defaultdict(list)
    employee_works = defaultdict(list)

    for work in works:
        period = month_of(work.work_date)
        revenue = amount(work.customer_charge) if work.ownership == Ownership.CUSTOMER else ZERO
        cost = amount(work.employee_cost)

        customer_id = work.house.customer_id if work.ownership == Ownership.CUSTOMER and work.house_id else None
        villa_id = work.house_id
        employee_id = work.employee_id

        department = (
            work.service.department.name
            if work.service.department_id
            else "Unassigned"
        )
        service = work.service.name

        monthly[period]["work_revenue"] += revenue
        monthly[period]["employee_cost"] += cost

        customer_data[customer_id]["work_revenue"] += revenue
        customer_data[customer_id]["additional"] += amount(work.additional_charges) if work.ownership == Ownership.CUSTOMER else ZERO

        employee_data[employee_id]["revenue"] += revenue
        employee_data[employee_id]["cost"] += cost
        employee_data[employee_id]["hours"] += amount(work.hours)
        employee_data[employee_id]["entries"] += 1

        villa_data[villa_id]["work_revenue"] += revenue
        villa_data[villa_id]["employee_cost"] += cost

        department_data[department]["revenue"] += revenue
        department_data[department]["cost"] += cost

        service_data[service]["revenue"] += revenue
        service_data[service]["cost"] += cost

        if work.service.department_id:
            department_performance[work.service.department_id][period]["revenue"] += revenue
            department_performance[work.service.department_id][period]["cost"] += cost
        customer_works[customer_id].append(work)
        employee_works[employee_id].append(work)

    for invoice in invoices:
        value = amount(invoice.amount)
        period = month_of(invoice.invoice_date)

        supplier_data[invoice.supplier_id]["invoices"] += value
        supplier_invoices[invoice.supplier_id].append(invoice)

        if invoice.ownership == Ownership.COMPANY:
            # Supplier balance above retains the full original invoice. Only
            # the unallocated share of a posted communal invoice is operating cost.
            shared_charge = shared_invoices_by_id.get(invoice.pk)
            company_cost = amount(shared_charge.unallocated_amount) if shared_charge else value
            monthly[period]["supplier_invoices"] += company_cost
            if invoice.department_id:
                department_data[invoice.department.name]["invoices"] += company_cost
                department_performance[invoice.department_id][period]["cost"] += company_cost
        elif invoice.ownership == Ownership.CUSTOMER and invoice.house_id:
            customer_id = invoice.house.customer_id
            customer_data[customer_id]["invoices"] += value
            villa_data[invoice.house_id]["invoices"] += value
            customer_invoices[customer_id].append(invoice)

    # The original work and invoice loops already count each physical source once.
    # Shared allocations supply only customer attribution and earned service revenue.
    for charge in posted_charges:
        period = month_of(charge.charge_date)
        sources = list(charge.work_sources.all()) if charge.kind == "work" else []
        service = sources[0].work_entry.service.name if sources else "Shared work"
        for allocation in charge.allocations.all():
            cid, hid = allocation.customer_id, allocation.house_id
            value = amount(allocation.amount)
            customer_shared_allocations[cid].append(allocation)
            _apply_shared_customer_line(allocation, customer_data[cid])
            if charge.kind == "invoice":
                villa_data[hid]["invoices"] += value
                continue
            cost = amount(allocation.employee_cost)
            monthly[period]["work_revenue"] += value
            villa_data[hid]["work_revenue"] += value
            villa_data[hid]["employee_cost"] += cost
            # Move the attributed cost out of the unassigned villa bucket.
            # Company totals and original employee cost remain unchanged.
            villa_data[None]["employee_cost"] -= cost
            department_data[charge.department.name]["revenue"] += value
            department_performance[charge.department_id][period]["revenue"] += value
            service_data[service]["revenue"] += value
        for source in sources:
            employee_data[source.work_entry.employee_id]["revenue"] += shared_entry_revenue.get(source.work_entry_id, ZERO)

    for program in programs:
        if not program.house_id:
            continue

        customer_id = program.house.customer_id
        months = program_months(program, today)

        if months:
            customer_programs[customer_id].append(program)

        for period in months:
            value = amount(program.price)

            monthly[period]["program_revenue"] += value
            customer_data[customer_id]["program_revenue"] += value
            villa_data[program.house_id]["program_revenue"] += value

    # Allocate subscription revenue to eligible employee work, once per program/month.
    employee_subscription_months = defaultdict(lambda: defaultdict(lambda: ZERO))
    program_map = defaultdict(list)
    for p in programs:
        program_map[(p.house_id, p.program_type)].append(p)
    groups = defaultdict(lambda: defaultdict(lambda: ZERO))
    for w in works:
        kind = PROGRAM_DEPARTMENTS.get(w.service.name.strip().lower())
        if (w.ownership != Ownership.CUSTOMER or not kind or not w.service.department_id
                or PROGRAM_DEPARTMENTS.get(w.service.department.name.strip().lower()) != kind
                or w.is_special or w.customer_charge != ZERO or w.hours <= ZERO):
            continue
        for p in program_map.get((w.house_id, kind), []):
            if w.work_date < (p.start_date or timezone.localdate(p.house.created_at)) or (p.end_date and w.work_date > p.end_date):
                continue
            groups[(p.pk, month_of(w.work_date))][w.employee_id] += w.hours
    prices = {p.pk: p.price for p in programs}
    for (pid, period), weights in groups.items():
        total = sum(weights.values(), ZERO)
        cumulative = previous = ZERO
        for eid, hours in sorted(weights.items(), key=lambda pair: str(pair[0])):
            cumulative += hours
            current = round_money(prices[pid] * cumulative / total)
            share = current - previous
            employee_data[eid]["revenue"] += share
            employee_subscription_months[eid][period] += share
            previous = current

    for movement in customer_movements(cutoff=today):
        period = month_of(movement.movement_date or timezone.localtime(movement.created_at).date())
        value = round_money(movement.quantity * movement.selling_price)
        monthly[period]["material_revenue"] += value
        customer_data[movement.house.customer_id]["material_revenue"] += value
        villa_data[movement.house_id]["material_revenue"] += value
        if movement.purchase_unit_cost is not None:
            villa_data[movement.house_id]["material_cost"] += round_money(movement.quantity * movement.purchase_unit_cost)
        else:
            villa_data[movement.house_id]["unknown_material_cost"] += 1

    for model, field, date_field in ((IKA, "amount", "period"), (IkaGift, "amount", "period"), (Company_Gas, "price_total", "date"), (DepartmentCost, "amount", "cost_date")):
        for day, value in model.objects.filter(**{date_field + "__lte": today}).values_list(date_field, field):
            monthly[month_of(day)]["overhead"] += amount(value)

    for model, field, date_field in ((IKA, "amount", "period"), (IkaGift, "amount", "period"), (Company_Gas, "price_total", "date")):
        for eid, value in model.objects.filter(**{date_field + "__lte": today}).values_list("employee_id", field):
            employee_data[eid]["overhead"] += amount(value)
    department_names = {d.pk: d.name for d in departments}
    for hid, did, day, value in DepartmentCost.objects.filter(cost_date__lte=today).values_list("house_id", "department_id", "cost_date", "amount"):
        period = month_of(day)
        if did is not None:
            department_performance[did][period]["cost"] += amount(value)
        villa_data[hid]["overhead"] += amount(value)
        department_data[department_names.get(did)]["overhead"] += amount(value)
    for period in list(monthly):
        year, month = map(int, period.split("-"))
        start, end = get_month_dates(year, month)
        for (hid, did), (ika, gas) in monthly_employee_expenses(year, month).items():
            if did is not None:
                department_performance[did][period]["cost"] += ika + gas
            villa_data[hid]["overhead"] += ika + gas
            department_data[department_names.get(did)]["overhead"] += ika + gas
        for d in departments:
            program_revenue = department_program_revenue(d, start, min(end, today))
            department_data[d.name]["program_revenue"] += program_revenue
            if program_revenue:
                department_performance[d.pk][period]["revenue"] += program_revenue

    for payment in customer_payments:
        value = amount(payment.amount)

        monthly[month_of(payment.payment_date)][
            "customer_payments"
        ] += value

        info = customer_data[payment.customer_id]
        info["paid"] += value
        customer_payment_records[payment.customer_id].append(payment)

    for payment in supplier_payments:
        value = amount(payment.amount)

        monthly[month_of(payment.payment_date)][
            "supplier_payments"
        ] += value

        supplier_data[payment.supplier_id]["paid"] += value
        supplier_payment_records[payment.supplier_id].append(payment)

    def financials(values):
        work_revenue = values["work_revenue"]
        program_revenue = values["program_revenue"]
        employee_cost = values["employee_cost"]
        invoice_cost = values["supplier_invoices"]

        revenue = work_revenue + program_revenue + values["material_revenue"]
        gross_margin = revenue - employee_cost
        result = gross_margin - invoice_cost - values["overhead"]

        margin_percent = (
            result / revenue * 100
            if revenue else ZERO
        )

        return {
            "revenue": revenue,
            "gross_margin": gross_margin,
            "gross_margin_percent": margin_percent,
            "result": result,
            "employee_cost": employee_cost,
            "invoice_cost": invoice_cost,
            "overhead": values["overhead"],
            "customer_payments": values["customer_payments"],
            "supplier_payments": values["supplier_payments"],
        }

    annual = defaultdict(
        lambda: defaultdict(lambda: ZERO)
    )

    total_values = defaultdict(lambda: ZERO)

    for period, values in monthly.items():
        year = period[:4]

        for key, value in values.items():
            annual[year][key] += value
            total_values[key] += value

    overall = financials(total_values)
    this_year = financials(annual[str(today.year)])
    this_month = financials(monthly[today.strftime("%Y-%m")])

    monthly_revenue = [
        (
            period,
            financials(monthly[period])["revenue"],
        )
        for period in sorted(monthly)
    ]

    def summary_text(fin):
        return (
            f"Total revenue: {money(fin['revenue'])}. "
            f"Recorded gross margin: {money(fin['gross_margin'])}. "
            f"Net operating profit percentage: "
            f"{fin['gross_margin_percent']:.1f}%. "
            f"Employee work costs: {money(fin['employee_cost'])}. "
            f"Company invoice costs: {money(fin['invoice_cost'])}. "
            f"IKA, gifts, fuel and other department costs: {money(fin['overhead'])}. "
            f"Net operating profit: {money(fin['result'])}. "
            f"Customer payments: {money(fin['customer_payments'])}. "
            f"Supplier payments: {money(fin['supplier_payments'])}."
        )

    def period_rows(source):
        rows = []

        for period in sorted(source):
            fin = financials(source[period])

            rows.append((
                period,
                money(fin["revenue"]),
                money(fin["gross_margin"]),
                f"{fin['gross_margin_percent']:.1f}%",
                money(fin["result"]),
                money(fin["customer_payments"]),
            ))

        return rows

    def entity_performance_sections(source):
        yearly = defaultdict(lambda: defaultdict(lambda: ZERO))
        for period, values in source.items():
            for key, value in values.items():
                yearly[period[:4]][key] += value

        def rows(periods):
            for period, values in sorted(periods.items()):
                revenue, cost = values["revenue"], values["cost"]
                profit = revenue - cost
                yield (period, money(revenue), money(cost), money(profit),
                       f"{profit / revenue * 100:.1f}%" if revenue else "N/A",
                       str(values["unknown"]))

        sections = []
        for label, period_label, periods in (("Monthly", "Month", source), ("Annual", "Year", yearly)):
            headers = [period_label, "Revenue", "Operating costs", "Net operating profit", "Net profit %"]
            data = list(rows(periods))
            if any(v["unknown"] for v in source.values()):
                headers.append("Unknown material costs")
            else:
                data = [row[:-1] for row in data]
            sections.extend([("heading", f"{label} financial performance", None), ("table", "", (headers, data))])
        sections.append(("text", "", "Net profit percentage = net operating profit divided by revenue. N/A means no revenue. Current periods are through the report date. Annual percentages use annual totals, not average monthly percentages."))
        if any(v["unknown"] for v in source.values()):
            sections.append(("text", "", "Material issues with unknown purchase cost are counted in revenue but their missing costs are excluded; reported profit may therefore be overstated."))
        return sections

    executive_sections = [
        ("heading", "Business at a glance", None),
        (
            "text", "",
            f"{len(customers)} customers | "
            f"{len(villas)} villas | "
            f"{len(employees)} staff | "
            f"{len(suppliers)} suppliers | "
            f"{len(works)} work entries | "
            f"{len(invoices)} invoices."
        ),

        ("heading", "Current month", None),
        ("text", "", summary_text(this_month)),

        ("heading", "Current year", None),
        ("text", "", summary_text(this_year)),

        ("heading", "All recorded history", None),
        ("text", "", summary_text(overall)),

        ("heading", "Monthly revenue trend", None),
        ("chart", "", monthly_revenue[-12:]),

        ("heading", "Monthly financial performance", None),
        (
            "table", "",
            (
                [
                    "Month", "Revenue", "Gross margin",
                    "Net profit %", "Net operating profit", "Collected"
                ],
                period_rows(monthly)[-12:],
            )
        ),

        ("heading", "Annual financial performance", None),
        (
            "table", "",
            (
                [
                    "Year", "Revenue", "Gross margin",
                    "Net profit %", "Net operating profit", "Collected"
                ],
                period_rows(annual),
            )
        ),

        ("heading", "Financial interpretation", None),
        (
            "text", "",
            "Revenue includes individual and shared work customer charges, "
            "monthly villa-program revenue and material sales. Recorded gross margin "
            "subtracts employee work-entry costs. The result after "
            "invoices also subtracts company-owned supplier invoice expenses and the unreimbursed portion of shared invoices. "
            "The result also subtracts IKA, gifts, fuel and other department costs. "
            "These are management calculations, not audited profit."
        ),
        (
            "text", "",
            "Customer account balances additionally include "
            "villa-linked supplier invoices and posted shared invoice allocations. "
            "Reimbursed invoice amounts are not counted again as company "
            "revenue or operating expenses. These management balances use recorded amounts before any statement VAT adjustment. All customer payments reduce the combined customer account balance."
        ),
    ]

    output = TemporaryFile()
    root = f"Business_Overview_{today:%Y-%m-%d}"

    with ZipFile(output, "w", ZIP_DEFLATED, allowZip64=True) as archive:

        archive.writestr(
            f"{root}/00_Executive_Overview.pdf",
            create_pdf(
                "PAROS KATOIKIA | Executive Overview",
                f"Management report | {today:%d/%m/%Y}",
                executive_sections,
            ),
        )

        pdf_table(
            archive,
            f"{root}/01_Financials/Monthly_Performance.pdf",
            [
                "Month", "Revenue", "Gross margin",
                "Net profit %", "Net operating profit", "Collected"
            ],
            period_rows(monthly),
        )

        pdf_table(
            archive,
            f"{root}/01_Financials/Annual_Performance.pdf",
            [
                "Year", "Revenue", "Gross margin",
                "Net profit %", "Net operating profit", "Collected"
            ],
            period_rows(annual),
        )

        pdf_table(
            archive,
            f"{root}/01_Financials/All_Work_Entries.pdf",
            [
                "Date", "Customer", "Villa",
                "Employee", "Service", "Hours",
                "Description", "Attributed revenue", "Cost"
            ],
            [
                (
                    w.work_date,
                    "Shared group" if w.pk in shared_work_groups else (w.house.customer.name if w.house_id and w.house.customer_id else "Company"),
                    shared_work_groups.get(w.pk, w.house.name if w.house_id else "—"),
                    str(w.employee),
                    w.service.name,
                    w.hours,
                    w.description,
                    money(amount(w.customer_charge) + shared_entry_revenue.get(w.pk, ZERO)),
                    money(w.employee_cost),
                )
                for w in works
            ],
        )

        pdf_table(
            archive,
            f"{root}/02_Customers/Customer_Balances.pdf",
            [
                "Customer", "Work", "Programs", "Materials", "Additional",
                "Invoices", "Paid", "Balance"
            ],
            [
                (
                    c.name,
                    money(customer_data[c.pk]["work_revenue"]),
                    money(customer_data[c.pk]["program_revenue"]),
                    money(customer_data[c.pk]["material_revenue"]),
                    money(customer_data[c.pk]["additional"]),
                    money(customer_data[c.pk]["invoices"]),
                    money(customer_data[c.pk]["paid"]),
                    money(
                        customer_data[c.pk]["work_revenue"]
                        + customer_data[c.pk]["program_revenue"]
                        + customer_data[c.pk]["material_revenue"]
                        + customer_data[c.pk]["additional"]
                        + customer_data[c.pk]["invoices"]
                        - customer_data[c.pk]["paid"]
                    ),
                )
                for c in customers
            ],
        )

        for customer in customers:
            cid = customer.pk
            info = customer_data[cid]

            folder = (
                f"{root}/02_Customers/"
                f"{cid}_{safe(customer.name)}"
            )

            owned_villas = [
                villa for villa in villas
                if villa.customer_id == cid
            ]

            statement = _build_pdf(
                customer,
                owned_villas,
                customer_works[cid],
                customer_invoices[cid],
                customer_programs[cid],
                customer_payment_records[cid],
                today,
                shared_allocations=customer_shared_allocations[cid],
            )

            archive.writestr(
                f"{folder}/Customer_Statement.pdf",
                statement,
            )

            pdf_table(
                archive,
                f"{folder}/Work_Entries.pdf",
                [
                    "Date", "Villa", "Employee",
                    "Service", "Hours", "Description", "Charge"
                ],
                [
                    (
                        w.work_date,
                        w.house.name if w.house_id else "—",
                        str(w.employee),
                        w.service.name,
                        w.hours,
                        w.description,
                        money(w.customer_charge),
                    )
                    for w in customer_works[cid]
                ] + [
                    (row[0], row[1], "Shared team", row[2], row[3], row[4], row[5])
                    for row in _shared_work_activity_rows(customer_shared_allocations[cid])
                ],
            )

            if customer_shared_allocations[cid]:
                pdf_table(
                    archive, f"{folder}/Shared_Charges.pdf",
                    ["Date", "Group", "Villa", "Type", "Reference", "Allocated charge"],
                    [(a.charge.charge_date, a.charge.group_name_snapshot, a.house.name,
                      a.charge.get_kind_display(), a.charge.invoice.invoice_number if a.charge.invoice_id else "Shared work",
                      money(a.amount)) for a in customer_shared_allocations[cid]],
                )

            add_customer_files(archive, folder, owned_villas, customer_invoices[cid], today)

        pdf_table(
            archive,
            f"{root}/03_Suppliers/Supplier_Balances.pdf",
            ["Supplier", "Invoices", "Paid", "Balance"],
            [
                (
                    s.name,
                    money(supplier_data[s.pk]["invoices"]),
                    money(supplier_data[s.pk]["paid"]),
                    money(
                        supplier_data[s.pk]["invoices"]
                        - supplier_data[s.pk]["paid"]
                    ),
                )
                for s in suppliers
            ],
        )

        for supplier in suppliers:
            sid = supplier.pk
            info = supplier_data[sid]
            folder = (
                f"{root}/03_Suppliers/"
                f"{sid}_{safe(supplier.name)}"
            )

            supplier_months = defaultdict(lambda: ZERO)

            for invoice in supplier_invoices[sid]:
                supplier_months[
                    month_of(invoice.invoice_date)
                ] += amount(invoice.amount)

            archive.writestr(
                f"{folder}/Supplier_Summary.pdf",
                create_pdf(
                    f"Supplier | {supplier.name}",
                    f"Supplier report | {today:%d/%m/%Y}",
                    [
                        ("heading", "Financial position", None),
                        (
                            "text", "",
                            f"Total invoiced: {money(info['invoices'])}. "
                            f"Total paid: {money(info['paid'])}. "
                            f"Outstanding: "
                            f"{money(info['invoices'] - info['paid'])}."
                        ),
                        ("heading", "Monthly invoice amounts", None),
                        (
                            "chart", "",
                            sorted(supplier_months.items())[-12:]
                        ),
                        ("heading", "Company context", None),
                        (
                            "text", "",
                            f"Company revenue: "
                            f"{money(overall['revenue'])}. "
                            f"Company net operating profit: "
                            f"{money(overall['result'])}. "
                            "These company totals are context, not "
                            "revenue generated by the supplier."
                        ),
                    ],
                ),
            )

            pdf_table(
                archive,
                f"{folder}/Invoices.pdf",
                [
                    "Date", "Invoice", "Villa",
                    "Department", "Amount", "Description"
                ],
                [
                    (
                        i.invoice_date,
                        i.invoice_number,
                        shared_invoices_by_id[i.pk].group_name_snapshot if i.pk in shared_invoices_by_id else (i.house.name if i.house_id else "General"),
                        i.department.name,
                        money(i.amount),
                        i.description,
                    )
                    for i in supplier_invoices[sid]
                ],
            )

            pdf_table(
                archive,
                f"{folder}/Payments.pdf",
                ["Date", "Reference", "Amount"],
                [
                    (
                        p.payment_date,
                        p.invoice.invoice_number if p.invoice_id else (p.reference or "Unallocated"),
                        money(p.amount),
                    )
                    for p in supplier_payment_records[sid]
                ],
            )

            for invoice in supplier_invoices[sid]:
                add_attachment(
                    archive,
                    f"{folder}/Invoice_Attachments",
                    invoice,
                )

        pdf_table(
            archive,
            f"{root}/04_Staff/Staff_Performance.pdf",
            [
                "Employee", "Entries", "Hours",
                "Revenue", "Work cost", "IKA/gifts/fuel", "Net operating profit"
            ],
            [
                (
                    str(e),
                    employee_data[e.pk]["entries"],
                    employee_data[e.pk]["hours"],
                    money(employee_data[e.pk]["revenue"]),
                    money(employee_data[e.pk]["cost"]),
                    money(employee_data[e.pk]["overhead"]),
                    money(
                        employee_data[e.pk]["revenue"]
                        - employee_data[e.pk]["cost"] - employee_data[e.pk]["overhead"]
                    ),
                )
                for e in employees
            ],
        )

        for employee in employees:
            eid = employee.pk
            info = employee_data[eid]
            folder = (
                f"{root}/04_Staff/"
                f"{eid}_{safe(str(employee))}"
            )

            employee_months = defaultdict(lambda: ZERO, employee_subscription_months[eid])

            for work in employee_works[eid]:
                employee_months[
                    month_of(work.work_date)
                ] += amount(work.customer_charge) + shared_entry_revenue.get(work.pk, ZERO)

            archive.writestr(
                f"{folder}/Staff_Summary.pdf",
                create_pdf(
                    f"Staff | {employee}",
                    f"Work performance | {today:%d/%m/%Y}",
                    [
                        ("heading", "Recorded work", None),
                        (
                            "text", "",
                            f"Entries: {info['entries']}. "
                            f"Hours: {info['hours']}. "
                            f"Revenue including allocated subscriptions and shared work: {money(info['revenue'])}. "
                            f"Recorded work cost: {money(info['cost'])}. "
                            f"IKA, gifts and fuel: {money(info['overhead'])}. "
                            f"Net operating profit: {money(info['revenue'] - info['cost'] - info['overhead'])}."
                        ),
                        ("heading", "Monthly attributed revenue", None),
                        (
                            "chart", "",
                            sorted(employee_months.items())[-12:]
                        ),
                        ("heading", "Important note", None),
                        (
                            "text", "",
                            "Work cost is based on saved work entries. "
                            "It may not include full payroll, taxes, "
                            "benefits, or fixed monthly salaries."
                        ),
                    ],
                ),
            )

            pdf_table(
                archive,
                f"{folder}/Work_Entries.pdf",
                [
                    "Date", "Customer", "Villa",
                    "Service", "Hours", "Description",
                    "Revenue", "Work cost"
                ],
                [
                    (
                        w.work_date,
                        "Shared group" if w.pk in shared_work_groups else (w.house.customer.name if w.house_id and w.house.customer_id else "Company"),
                        shared_work_groups.get(w.pk, w.house.name if w.house_id else "—"),
                        w.service.name,
                        w.hours,
                        w.description,
                        money(amount(w.customer_charge) + shared_entry_revenue.get(w.pk, ZERO)),
                        money(w.employee_cost),
                    )
                    for w in employee_works[eid]
                ],
            )

        for villa in villas:
            info = villa_data[villa.pk]
            revenue = (
                info["work_revenue"]
                + info["program_revenue"]
                + info["material_revenue"]
            )
            margin = revenue - info["employee_cost"] - info["overhead"] - info["material_cost"]

            archive.writestr(
                f"{root}/05_Villas/"
                f"{villa.pk}_{safe(villa.name)}.pdf",
                create_pdf(
                    f"Villa | {villa.name}",
                    f"Customer: {villa.customer.name}",
                    [
                        ("heading", "Financial performance", None),
                        (
                            "text", "",
                            f"Total revenue: {money(revenue)}. "
                            f"Net operating profit (recorded costs): {money(margin)}. "
                            f"Material purchase cost: {money(info['material_cost'])}. "
                            f"Allocated and direct overhead: {money(info['overhead'])}. "
                            f"Material issues with unknown cost: {info['unknown_material_cost']}. "
                            f"Customer invoice reimbursements: "
                            f"{money(info['invoices'])}. "
                            "Reimbursements are excluded from operating margin."
                        ),
                    ],
                ),
            )

        for department in departments:
            info = department_data[department.name]

            archive.writestr(
                f"{root}/06_Departments/"
                f"{department.pk}_{safe(department.name)}.pdf",
                create_pdf(
                    f"Department | {department.name}",
                    f"Performance report | {today:%d/%m/%Y}",
                    [
                        ("heading", "Financial performance", None),
                        (
                            "text", "",
                            f"Work revenue: {money(info['revenue'])}. "
                            f"Employee work costs: {money(info['cost'])}. "
                            f"Program revenue: {money(info['program_revenue'])}. "
                            f"IKA, gifts, fuel and department expenses: {money(info['overhead'])}. "
                            f"Company invoice costs: "
                            f"{money(info['invoices'])}. "
                            f"Net operating profit: "
                            f"{money(info['revenue'] + info['program_revenue'] - info['cost'] - info['invoices'] - info['overhead'])}."
                        ),
                        *entity_performance_sections(department_performance[department.pk]),
                        ("text", "", "Department revenue includes work and matching monthly programs. Costs include recorded labour, allocated IKA, gifts and fuel, company invoices and direct department expenses. Material sales are not attributed to departments."),
                    ],
                ),
            )

        for service_name, info in sorted(service_data.items()):
            archive.writestr(
                f"{root}/07_Services/{safe(service_name)}.pdf",
                create_pdf(
                    f"Service | {service_name}",
                    f"Performance report | {today:%d/%m/%Y}",
                    [
                        ("heading", "Financial performance", None),
                        (
                            "text", "",
                            f"Total work revenue: "
                            f"{money(info['revenue'])}. "
                            f"Recorded work costs: "
                            f"{money(info['cost'])}. "
                            f"Recorded gross margin: "
                            f"{money(info['revenue'] - info['cost'])}."
                        ),
                    ],
                ),
            )

        archive.writestr(
            f"{root}/00_Report_Guide.pdf",
            create_pdf(
                "Financial Reporting Guide",
                f"PAROS KATOIKIA | {today:%d/%m/%Y}",
                [
                    ("heading", "Revenue", None),
                    (
                        "text", "",
                        "Revenue is recorded individual and shared work customer charges "
                        "plus full-month villa-program charges and material sales."
                    ),
                    ("heading", "Gross margin", None),
                    (
                        "text", "",
                        "Recorded gross margin is revenue minus "
                        "employee costs stored in work entries."
                    ),
                    ("heading", "Net operating profit", None),
                    (
                        "text", "",
                        "The calculated result also subtracts "
                        "company-owned supplier invoice expenses, unallocated shared invoice amounts, IKA, gifts, fuel and other department costs. This is not "
                        "a complete accounting net profit."
                    ),
                    ("heading", "Customer balances", None),
                    (
                        "text", "",
                        "Customer balances include villa-linked supplier invoices and posted shared invoice allocations. "
                        "These reimbursements are not counted again as business revenue. "
                        "The overview uses recorded amounts before statement VAT adjustments."
                    ),
                    ("heading", "Reporting limitations", None),
                    (
                        "text", "",
                        "Future-dated records are excluded. "
                        "Villa programs are charged for whole "
                        "overlapping months without proration. "
                        "Programs missing a start date use the villa creation date. "
                        "Linked payments are assigned to individual invoices. "
                        "Unlinked supplier payments remain supplier-account payments. "
                        "All customer payments reduce the combined customer account balance. Supplier balances include both ownership types."
                    ),
                    ("heading", "Confidentiality", None),
                    (
                        "text", "",
                        "This export contains confidential customer, "
                        "supplier and employee information. "
                        "Store it securely and restrict access."
                    ),
                ],
            ),
        )

    output.seek(0)
    response = FileResponse(output, content_type="application/zip")

    response["Content-Disposition"] = (
        f'attachment; filename="{root}.zip"'
    )
    response["Cache-Control"] = "private, no-store"

    return response


def build_customer_financial_analysis(customer, today=None):
    """Render the existing all-history analysis for just one customer."""
    today = today or timezone.localdate()
    cid = customer.pk
    info = defaultdict(lambda: ZERO)
    customer_performance = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: ZERO)))
    customer_department = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: ZERO)))
    customer_material_months = defaultdict(lambda: defaultdict(lambda: ZERO))
    customer_works = defaultdict(list)
    customer_programs = defaultdict(list)
    departments = list(Department.objects.order_by("pk"))
    department_names = {d.pk: d.name for d in departments}
    program_department_ids = {}
    for d in departments:
        kind = PROGRAM_DEPARTMENTS.get(d.name.strip().lower())
        if kind:
            program_department_ids.setdefault(kind, d.pk)
    house_ids = list(House.objects.filter(customer=customer, is_company_property=False).values_list("pk", flat=True))
    for work in WorkEntry.objects.filter(ownership=Ownership.CUSTOMER, house__customer=customer, work_date__lte=today).select_related("service__department"):
        period = month_of(work.work_date)
        revenue, cost = amount(work.customer_charge), amount(work.employee_cost)
        info["work_revenue"] += revenue
        info["additional"] += amount(work.additional_charges)
        info["employee_cost"] += cost
        customer_works[cid].append(work)
        for bucket in (customer_performance[cid][period], customer_department[cid][work.service.department_id]):
            bucket["revenue"] += revenue
            bucket["cost"] += cost
    for invoice in Invoice.objects.filter(ownership=Ownership.CUSTOMER, house__customer=customer, invoice_date__lte=today):
        info["invoices"] += amount(invoice.amount)
    shared_months = defaultdict(lambda: ZERO)
    shared_work_periods = set()
    for allocation in shared_villa_allocations(customer_id=cid, end=today).select_related("charge"):
        _apply_shared_customer_line(
            allocation, info, customer_performance[cid], customer_department[cid], shared_months
        )
        if allocation.charge.kind == "work":
            shared_work_periods.add(month_of(allocation.charge.charge_date))
    for program in VillaProgram.objects.filter(house_id__in=house_ids).select_related("house"):
        months = program_months(program, today)
        if months:
            customer_programs[cid].append(program)
        for period in months:
            value = amount(program.price)
            info["program_revenue"] += value
            customer_performance[cid][period]["revenue"] += value
            customer_department[cid][program_department_ids.get(program.program_type)]["revenue"] += value
    for movement in customer_movements(house_ids=house_ids, cutoff=today):
        period = month_of(movement.movement_date or timezone.localtime(movement.created_at).date())
        value = round_money(movement.quantity * movement.selling_price)
        info["material_revenue"] += value
        customer_material_months[cid][period] += value
        bucket = customer_performance[cid][period]
        bucket["revenue"] += value
        if movement.purchase_unit_cost is not None:
            bucket["cost"] += round_money(movement.quantity * movement.purchase_unit_cost)
        else:
            bucket["unknown"] += 1
    for hid, did, day, value in DepartmentCost.objects.filter(house_id__in=house_ids, cost_date__lte=today).values_list("house_id", "department_id", "cost_date", "amount"):
        customer_performance[cid][month_of(day)]["cost"] += amount(value)
        customer_department[cid][did]["cost"] += amount(value)
    # Allocations must use company-wide employee hours to preserve original shares.
    periods = {month_of(day) for day in WorkEntry.objects.filter(house_id__in=house_ids, work_date__lte=today, hours__gt=0).values_list("work_date", flat=True)}
    periods.update(shared_work_periods)
    for period in sorted(periods):
        year, month = map(int, period.split("-"))
        for (hid, did), (ika, gas) in monthly_employee_expenses(year, month).items():
            if hid in house_ids:
                customer_performance[cid][period]["cost"] += ika + gas
                customer_department[cid][did]["cost"] += ika + gas
    for payment in CustomerPayment.objects.filter(customer=customer, payment_date__lte=today).select_related("invoice"):
        value = amount(payment.amount)
        info["paid"] += value

    def performance_totals(source):
        totals = defaultdict(lambda: ZERO)
        for values in source.values():
            for key, value in values.items():
                totals[key] += value
        return totals

    def entity_performance_sections(source):
        yearly = defaultdict(lambda: defaultdict(lambda: ZERO))
        for period, values in source.items():
            for key, value in values.items():
                yearly[period[:4]][key] += value

        def rows(periods):
            for period, values in sorted(periods.items()):
                revenue, cost = values["revenue"], values["cost"]
                profit = revenue - cost
                yield (period, money(revenue), money(cost), money(profit),
                       f"{profit / revenue * 100:.1f}%" if revenue else "N/A",
                       str(values["unknown"]))

        sections = []
        for label, period_label, periods in (("Monthly", "Month", source), ("Annual", "Year", yearly)):
            headers = [period_label, "Revenue", "Operating costs", "Net operating profit", "Net profit %"]
            data = list(rows(periods))
            if any(v["unknown"] for v in source.values()):
                headers.append("Unknown material costs")
            else:
                data = [row[:-1] for row in data]
            sections.extend([("heading", f"{label} financial performance", None), ("table", "", (headers, data))])
        sections.append(("text", "", "Net profit percentage = net operating profit divided by revenue. N/A means no revenue. Current periods are through the report date. Annual percentages use annual totals, not average monthly percentages."))
        if any(v["unknown"] for v in source.values()):
            sections.append(("text", "", "Material issues with unknown purchase cost are counted in revenue but their missing costs are excluded; reported profit may therefore be overstated."))
        return sections

    def customer_department_sections(cid, totals):
        buckets = customer_department[cid]
        rows = []
        def make_row(label, revenue, cost):
            profit = revenue - cost
            return (label, money(revenue), money(cost), money(profit),
                    f"{profit / revenue * 100:.1f}%" if revenue else "N/A")
        for did, values in sorted(buckets.items(), key=lambda item: (
                -(item[1]["revenue"] - item[1]["cost"]),
                department_names.get(item[0], "Unassigned"))):
            rows.append(make_row(department_names.get(did, "Unassigned department"),
                                 values["revenue"], values["cost"]))
        remaining_revenue = totals["revenue"] - sum((v["revenue"] for v in buckets.values()), ZERO)
        remaining_cost = totals["cost"] - sum((v["cost"] for v in buckets.values()), ZERO)
        if remaining_revenue or remaining_cost:
            rows.append(make_row("Materials / other unattributed", remaining_revenue, remaining_cost))
        rows.append(make_row("Total customer", totals["revenue"], totals["cost"]))
        return [
            ("heading", "Department profitability breakdown (all recorded periods)", None),
            ("table", "", (["Department", "Revenue", "Operating costs", "Net operating profit", "Net profit %"], rows)),
            ("text", "", "Includes all villas of this customer. Department revenue includes work and matching subscriptions; costs include recorded labour, allocated IKA, gifts and fuel, and directly assigned department expenses. Company-wide overhead and customer invoice reimbursements are excluded. Material sales and known material costs are shown separately, not assigned to a department. Unmatched subscriptions are shown under Unassigned department."),
        ]

    revenue = (
        info["work_revenue"]
        + info["program_revenue"]
        + info["material_revenue"]
    )
    performance = customer_performance[cid]
    totals = performance_totals(performance)
    margin = totals["revenue"] - totals["cost"]

    customer_months = defaultdict(lambda: ZERO, customer_material_months[cid])
    for period, value in shared_months.items():
        customer_months[period] += value

    for work in customer_works[cid]:
        customer_months[month_of(work.work_date)] += (
            amount(work.customer_charge)
        )

    for program in customer_programs[cid]:
        for period in program_months(program, today):
            customer_months[period] += amount(program.price)

    return create_pdf(
            f"Customer | {customer.name}",
            f"Financial analysis | {today:%d/%m/%Y}",
            [
                ("heading", "Revenue and net operating profit", None),
                (
                    "text", "",
                    f"Total revenue: {money(revenue)}. "
                    f"Recorded employee work costs: "
                    f"{money(info['employee_cost'])}. "
                    f"Total recorded operating costs: {money(totals['cost'])}. "
                    f"Net operating profit: {money(margin)}."
                ),
                ("heading", "Account balance", None),
                (
                    "text", "",
                    f"Individual and shared invoice reimbursements: "
                    f"{money(info['invoices'])}. "
                    f"Customer payments received: {money(info['paid'])}. "
                    f"Recorded balance (before statement VAT adjustments): "
                    f"{money(revenue + info['additional'] + info['invoices'] - info['paid'])}."
                ),
                ("heading", "Monthly revenue", None),
                (
                    "chart", "",
                    sorted(customer_months.items())[-12:]
                ),
                *customer_department_sections(cid, totals),
                *entity_performance_sections(performance),
                ("text", "", "Customer invoice reimbursements, payments and unassigned company overhead are excluded from operating profit. Costs include recorded labour, allocated IKA, gifts and fuel, direct villa department expenses and known material purchase costs."),
            ],
        )
