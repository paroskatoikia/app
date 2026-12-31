from django.shortcuts import render
from django.db import transaction
from django.core.exceptions import ValidationError as ModelValidationError
from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import ValidationError as APIValidationError

# Create your views here.
from rest_framework import viewsets, mixins
from .permissions import BusinessAccess, TechnicianReadAccess, TechnicianEntryAccess, is_technician
from rest_framework.decorators import action
from rest_framework.parsers import JSONParser, FormParser, MultiPartParser

from .models import (
    Customer,
    House,
    VillaProgram,
    GroupedVillaProgram,
    Department,
    ServiceCategory,
    VillaServicePrice,
    Employee,
    EmployeeGroup,
    WorkEntry,
    Invoice,
    DepartmentCost,
    VillaFinancialSummary,
    DepartmentFinancialSummary,
)

from .serializers import (
    CustomerSerializer,
    HouseSerializer,
    VillaProgramSerializer,
    DepartmentSerializer,
    ServiceCategorySerializer,
    VillaServicePriceSerializer,
    EmployeeSerializer,
    EmployeeGroupSerializer,
    WorkEntrySerializer,
    InvoiceSerializer,
    DepartmentCostSerializer,
    VillaFinancialSummarySerializer,
    DepartmentFinancialSummarySerializer,
)


class ConfidentialListMixin:
    """Default operational scope; confidential records are not listed or retrieved."""
    confidential_paths = ()

    def get_queryset(self):
        queryset = super().get_queryset()
        for path in self.confidential_paths:
            queryset = queryset.exclude(**{path: True})
        return queryset


class BaseModelViewSet(ConfidentialListMixin, viewsets.ModelViewSet):
    permission_classes = [BusinessAccess]

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    def perform_update(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise APIValidationError("This record is linked to other records and cannot be deleted.")


class CustomerViewSet(BaseModelViewSet):
    confidential_paths = ('is_confidential',)
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
    search_fields = ["name", "company_name", "email", "phone"]
    ordering_fields = ["name", "created_at"]

    @action(detail=False, methods=["post"], url_path="exact-name")
    def exact_name(self, request):
        """Operational discovery only; never unlocks financial endpoints."""
        import unicodedata
        from rest_framework.response import Response

        def normalize(value):
            value = unicodedata.normalize("NFD", value.casefold())
            return " ".join("".join(c for c in value if not unicodedata.category(c).startswith("M")).split())

        name = request.data.get("name") if isinstance(request.data, dict) else None
        if not isinstance(name, str) or len(name) > 500:
            raise APIValidationError({"name": "Enter the complete customer or villa name."})
        target = normalize(name)
        customer_ids = set()
        villa_ids = set()
        partial = request.data.get("language") == "en" and not is_technician(request.user)

        def matches(registered):
            value = normalize(registered or "")
            return all(term in value for term in target.split()) if partial else value == target

        if target or partial:
            customer_ids = {pk for pk, registered in Customer.objects.values_list("pk", "name").iterator()
                            if matches(registered)}
            villa_ids = {pk for pk, registered in
                         House.objects.filter(customer__isnull=False).values_list("pk", "name").iterator()
                         if matches(registered)}
        from django.db.models import Q
        houses = House.objects.filter(Q(customer_id__in=customer_ids) | Q(pk__in=villa_ids)).select_related(
            "customer").order_by("name", "pk")
        customer_ids.update(houses.values_list("customer_id", flat=True))
        customers = Customer.objects.filter(pk__in=customer_ids).order_by("name", "pk")
        # Return only selection metadata, not balances, statements or contact details.
        response = Response({
            "customers": list(customers.values("id", "name")),
            "villas": list(houses.values("id", "name", "customer_id")),
        })
        response["Cache-Control"] = "private, no-store"
        return response

    @action(
        detail=True,
        methods=["get"],
        url_path="export-statement",
    )
    def export_statement(self, request, pk=None):
        from django.core.exceptions import ValidationError
        from rest_framework.exceptions import ValidationError as APIValidationError
        from .customer_statement_export import export_customer_statement

        customer = self.get_object()
        month = request.query_params.get("month")

        try:
            output_format = request.query_params.get("output", "zip")
            if output_format not in ("zip", "pdf", "excel"):
                raise APIValidationError("Output must be zip, pdf or excel.")
            return export_customer_statement(customer, month=month, output_format=output_format)
        except ValidationError as exc:
            raise APIValidationError(exc.messages)

    def _download_statement_format(self, request, output_format):
        from django.core.exceptions import ValidationError
        from rest_framework.exceptions import ValidationError as APIValidationError
        from .customer_statement_export import export_customer_statement
        try:
            return export_customer_statement(self.get_object(), month=request.query_params.get("month"),
                                             output_format=output_format)
        except ValidationError as exc:
            raise APIValidationError(exc.messages)

    @action(detail=False, methods=["get"], url_path="statement-balances")
    def statement_balances(self, request):
        from django.core.exceptions import ValidationError
        from django.utils import timezone
        from rest_framework.response import Response
        from .customer_statement_export import export_customer_statement, _period_bounds

        today = timezone.localdate()
        month = request.query_params.get("month") or today.strftime("%Y-%m")
        try:
            start, _ = _period_bounds(month)
            if start > today:
                raise ValidationError("Future statement months are not available.")
        except (ValidationError, ValueError, OverflowError) as exc:
            raise APIValidationError(getattr(exc, "messages", ["Invalid statement month."]))
        current = month == today.strftime("%Y-%m")
        # The email workspace includes all customers for authorized staff.
        # Ordinary customer listings and other endpoints keep their existing scope.
        customers = (Customer.objects.all() if request.user.is_staff else self.get_queryset()).order_by("pk")
        from .customer_statement_export import communal_ledger
        ledger = communal_ledger(today)
        balances, recipients = [], []
        for customer in customers.iterator():
            row = export_customer_statement(customer, month=month, output_format="balance", ledger=ledger)
            balances.append({"customer_id": customer.pk, **row})
            recipients.append({"id": customer.pk, "name": customer.name,
                               "email": customer.email, "is_confidential": customer.is_confidential})
        response = Response({"month": month, "as_of": today.isoformat(),
                             "reminders_available": current, "balances": balances,
                             "customers": recipients})
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["get"], url_path="statement-pdf")
    def statement_pdf(self, request, pk=None):
        return self._download_statement_format(request, "pdf")

    @action(detail=True, methods=["get"], url_path="statement-excel")
    def statement_excel(self, request, pk=None):
        return self._download_statement_format(request, "excel")


class UtilityScanMixin:
    @action(detail=True, methods=["post"], url_path="utility-scan", parser_classes=[MultiPartParser])
    def utility_scan(self, request, pk=None):
        from .invoice_ocr import MAX_BYTES, scan_utility_page
        self.get_object()
        page = request.FILES.get("page")
        if not page or page.size > MAX_BYTES:
            raise APIValidationError("Provide one scanned page up to 20 MB.")
        try:
            result = scan_utility_page(page.read())
        except (ValueError, OSError, RuntimeError) as exc:
            raise APIValidationError("Cannot read this page. Review the scan manually.") from exc
        return Response(result, headers={"Cache-Control": "private, no-store"})


class HouseViewSet(UtilityScanMixin, BaseModelViewSet):
    confidential_paths = ('customer__is_confidential',)
    queryset = House.objects.select_related("customer").all()
    serializer_class = HouseSerializer
    search_fields = ["name", "area", "customer__name"]
    filterset_fields = ["customer", "is_company_property"]
    ordering_fields = ["name", "created_at"]

    @action(detail=True, methods=["get", "post"], url_path="utility-bills",
            parser_classes=[MultiPartParser, FormParser])
    def villa_bills(self, request, pk=None):
        from .models import HouseWaterBill, HouseElectricityBill
        from django.utils import timezone
        from .invoice_ocr import MAX_BYTES
        house = self.get_object()
        if house.is_company_property or not house.customer_id:
            raise APIValidationError("Select a customer villa.")
        models_by_kind = {"water": HouseWaterBill, "electricity": HouseElectricityBill}
        if request.method == "GET":
            rows = []
            for kind, model in models_by_kind.items():
                for bill in model.objects.filter(house=house).order_by("-invoice_date", "-pk")[:10]:
                    rows.append(dict(id=bill.pk, bill_type=kind, invoice_number=bill.invoice_number,
                                     invoice_date=bill.invoice_date or bill.billing_to,
                                     billing_from=bill.billing_from, billing_to=bill.billing_to,
                                     consumption=bill.billed_litres if kind == "water" else bill.consumption_kwh,
                                     total_amount=bill.total_amount, has_attachment=bool(bill.invoice_pdf)))
            return Response(sorted(rows, key=lambda row: row["invoice_date"], reverse=True)[:10])
        kind = request.data.get("bill_type")
        if kind not in models_by_kind:
            raise APIValidationError("Choose water or electricity.")
        pdf = request.FILES.get("invoice_pdf")
        if not pdf or pdf.size > MAX_BYTES or pdf.read(5) != b"%PDF-":
            raise APIValidationError("Attach a PDF up to 20 MB.")
        pdf.seek(0)
        data = {key: request.data.get(key, "").strip() for key in
                ("invoice_number", "invoice_date", "billing_from", "billing_to", "notes", "total_amount",
                 "meter_number", "supply_number")}
        if not data["invoice_number"] or not data["invoice_date"]:
            raise APIValidationError("Enter the invoice number and issue date.")
        quantity = request.data.get("consumption")
        if kind == "water":
            data["billed_litres"] = quantity
            for key in ("meter_start_litres", "meter_end_litres"):
                data[key] = request.data.get(key) or None
        else:
            data["consumption_kwh"] = quantity
            data["provider_name"] = request.data.get("provider_name", "")
        model = models_by_kind[kind]
        bill = model(house=house, invoice_pdf=pdf, **data)
        try:
            bill.full_clean()
        except ModelValidationError as exc:
            raise APIValidationError(exc.message_dict) from exc
        if bill.invoice_date > timezone.localdate():
            raise APIValidationError("Invoice date cannot be in the future.")
        with transaction.atomic():
            House.objects.select_for_update().get(pk=house.pk)
            if model.objects.filter(house=house, invoice_number__iexact=bill.invoice_number,
                                    invoice_date__year=bill.invoice_date.year).exists():
                raise APIValidationError("This bill has already been saved for this villa.")
            bill.save()
        return Response({"id": bill.pk}, status=201)

    @action(detail=True, methods=["get"],
            url_path=r"utility-bills/(?P<kind>water|electricity)/(?P<bill_id>[0-9]+)/attachment")
    def villa_bill_pdf(self, request, pk=None, kind=None, bill_id=None):
        from django.http import FileResponse, Http404
        from django.shortcuts import get_object_or_404
        from .models import HouseWaterBill, HouseElectricityBill
        model = HouseWaterBill if kind == "water" else HouseElectricityBill
        bill = get_object_or_404(model, pk=bill_id, house=self.get_object())
        if not bill.invoice_pdf:
            raise Http404
        try:
            return FileResponse(bill.invoice_pdf.open("rb"), as_attachment=True,
                                filename=f"{kind}-{bill.pk}.pdf", content_type="application/pdf")
        except FileNotFoundError as exc:
            raise Http404 from exc


class VillaProgramViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = VillaProgram.objects.select_related("house").all()
    serializer_class = VillaProgramSerializer
    filterset_fields = ["house", "program_type"]
    ordering_fields = ["program_type", "price", "start_date", "end_date"]


def _pricing_search(value, query):
    import unicodedata

    def normalize(text):
        text = unicodedata.normalize("NFD", str(text or ""))
        return "".join(c for c in text if not unicodedata.category(c).startswith("M")).lower().replace("ς", "σ")

    return all(term in normalize(value) for term in normalize(query).split())


def _pricing_pdf(title, subtitle, headers, rows, widths, filename, greek=False, total_row=False, wide=False,
                 details=()):
    """Printable, paginated pricing table using the existing statement PDF font."""
    from io import BytesIO
    from xml.sax.saxutils import escape
    from django.http import HttpResponse
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, LongTable, TableStyle, Spacer
    from .customer_statement_export import _font_names

    regular, bold = _font_names()
    teal = colors.HexColor("#115E59")
    ink = colors.HexColor("#1E293B")
    page_size = landscape(A4) if wide else A4
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=page_size, leftMargin=28, rightMargin=28,
                            topMargin=30, bottomMargin=36, title=title)
    style = ParagraphStyle("pricing", fontName=regular, fontSize=8.5, leading=12,
                           textColor=ink, splitLongWords=True)
    heading = ParagraphStyle("pricing-heading", parent=style, fontName=bold,
                             fontSize=19, leading=24, textColor=teal)
    sub = ParagraphStyle("pricing-subtitle", parent=style, fontSize=9.5, leading=14,
                         textColor=colors.HexColor("#475569"))
    header = ParagraphStyle("pricing-header", parent=style, fontName=bold, textColor=colors.white)
    emphasis = ParagraphStyle("pricing-total", parent=style, fontName=bold, textColor=teal)

    def cell(value, st=style):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), st)

    def make_table(headers, rows, widths):
        table_rows = [[cell(value, header) for value in headers]]
        for i, row in enumerate(rows):
            table_rows.append(
                [cell(value, emphasis if (total_row and i == len(rows) - 1) or j == len(row) - 1 and wide else style)
                 for j, value in enumerate(row)])
        table = LongTable(table_rows, colWidths=[(doc.width - 12) * portion for portion in widths],
                          repeatRows=1, splitInRow=1, hAlign="LEFT")
        commands = [
            ("BACKGROUND", (0, 0), (-1, 0), teal),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ]
        if total_row:
            commands += [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#CCFBF1")),
                         ("LINEABOVE", (0, -1), (-1, -1), 1, teal)]
        table.setStyle(TableStyle(commands))

        return table

    def footer(canvas, document):
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.line(28, 29, page_size[0] - 28, 29)
        canvas.setFont(regular, 8)
        canvas.setFillColor(ink)
        canvas.drawString(28, 17, "Εμπιστευτική αναφορά" if greek else "Confidential report")
        canvas.drawRightString(page_size[0] - 28, 17, ("Σελίδα " if greek else "Page ") + str(document.page))

    story = [cell(title, heading), Spacer(1, 9), cell(subtitle, sub), Spacer(1, 15),
             make_table(headers, rows, widths)]
    section = ParagraphStyle("fuel-month", parent=emphasis, fontSize=12, leading=18,
                             spaceBefore=20, spaceAfter=6, keepWithNext=True)
    for caption, columns, records in details:
        story.extend([cell(caption, section), make_table(columns, records, [.50, .25, .25])])
    doc.build(story,
              onFirstPage=footer, onLaterPages=footer)
    return HttpResponse(buffer.getvalue(), content_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
    })


def _department_pricing_pdf(records, params):
    from datetime import date
    from calendar import monthrange
    from decimal import Decimal
    greek = params.get("language") == "el"
    t = lambda en, el: el if greek else en
    month = params.get("month", timezone.localdate().strftime("%Y-%m"))
    try:
        start = date.fromisoformat(month + "-01")
        if not 1900 <= start.year <= 9998:
            raise ValueError()
        end = start.replace(day=monthrange(start.year, start.month)[1])
    except ValueError:
        raise APIValidationError({"month": "Invalid pricing month."})
    include_other = params.get("include_other") == "1"
    query = params.get("query", "")
    customers = {}
    types = {
        "bp": t("Basic management", "Βασική διαχείριση"),
        "gardening": t("Gardening", "Κηπουρική"),
        "pool": t("Pool", "Πισίνα"),
        "photovoltaic": t("Photovoltaic", "Φωτοβολταϊκά"),
        "desalination": t("Desalination", "Αφαλάτωση"),
    }
    active_types = {"bp", "gardening", "pool"}
    for record in records:
        in_month = bool(record["start_date"] and record["start_date"] <= end and
                        (not record["end_date"] or record["end_date"] >= start))
        if not in_month and not include_other:
            continue
        customer = customers.setdefault(record["customer_id"], {
            "name": record["customer_name"], "villas": set(), "programs": {}, "is_plot": record.get("is_plot", False),
        })
        key = record["program_type"]
        types.setdefault(key, key)
        active_types.add(key)
        customer["villas"].add(record["house_name"])
        customer["programs"].setdefault(key, []).append((record, in_month))
    columns = [key for key in types if key in active_types]
    matching = [c for c in customers.values() if _pricing_search(
        " ".join([c["name"], *sorted(c["villas"])]), query)]
    matching.sort(key=lambda c: c["name"].casefold())

    def money(value):
        return f"€{Decimal(value):,.2f}"

    def display(value):
        return value.strftime("%d/%m/%Y") if value else "—"

    totals = [Decimal(0) for _ in columns]
    rows = []
    for customer in matching:
        row = [customer["name"] + "\n" + (
            t("Plot", "Οικόπεδο") if customer["is_plot"] else str(len(customer["villas"])) + " " + t("villas",
                                                                                                     "βίλες"))]
        customer_total = Decimal(0)
        for i, key in enumerate(columns):
            entries = customer["programs"].get(key, [])
            parts = []
            subtotal = Decimal(0)
            for record, in_month in entries:
                price = Decimal(record["price"])
                if in_month:
                    subtotal += price
                parts.append(money(price) + "\n" + record["house_name"] + "\n" +
                             display(record["start_date"]) + " – " +
                             (display(record["end_date"]) if record["end_date"] else t("Open-ended", "Χωρίς λήξη")) +
                             ("" if in_month else "\n" + t("Outside selected month", "Εκτός επιλεγμένου μήνα")))
            if len(entries) > 1:
                parts.append(t("Subtotal", "Υποσύνολο") + ": " + money(subtotal))
            row.append("\n\n".join(parts) or "—")
            totals[i] += subtotal
            customer_total += subtotal
        rows.append(row + [money(customer_total)])
    rows.append([t("All matching totals", "Σύνολα αναζήτησης")] +
                [money(value) for value in totals] + [money(sum(totals))])
    subtitle = (
            t("Pricing month", "Μήνας χρέωσης") + ": " + month + "   |   " +
            str(len(matching)) + " " + t("customers / plots", "πελάτες / οικόπεδα") + "   |   " +
            t("Monthly total", "Μηνιαίο σύνολο") + ": " + money(sum(totals)) + "\n" +
            t("Full monthly fees for contracts overlapping the selected month. Includes confidential customers.",
              "Πλήρεις μηνιαίες χρεώσεις συμβολαίων που καλύπτουν τον επιλεγμένο μήνα. Περιλαμβάνονται οι εμπιστευτικοί πελάτες.")
    )
    if include_other:
        subtitle += "\n" + t("Other periods are shown and excluded from totals.",
                             "Οι άλλες περίοδοι εμφανίζονται χωρίς να υπολογίζονται στα σύνολα.")
    if query.strip():
        subtitle += "\n" + t("Search", "Αναζήτηση") + ": " + query
    return _pricing_pdf(
        t("Customer monthly program pricing", "Μηνιαίες χρεώσεις προγραμμάτων ανά πελάτη"),
        subtitle, [t("Customer / plot", "Πελάτης / οικόπεδο")] + [types[k] for k in columns] +
                  [t("Monthly total", "Μηνιαίο σύνολο")], rows,
                  [0.18] + [0.70 / len(columns)] * len(columns) + [0.12],
        f"department-program-pricing-{month}.pdf", greek, total_row=True, wide=True,
    )


def _merge_pool_subscriptions(records, today):
    """One display row per villa/plot; keep the original billing contracts intact."""
    from decimal import Decimal, ROUND_HALF_UP

    def month_number(day):
        return day.year * 12 + day.month - 1

    groups = {}
    for record in records:
        row = dict(record)
        created_at = row.pop("house__created_at", None)
        effective_start = row["start_date"] or (
            timezone.localdate(created_at) if created_at else today
        )
        groups.setdefault(row["house_id"], []).append((row, effective_start))

    result = []
    for contracts in groups.values():
        row = dict(contracts[0][0])
        row["contract_count"] = len(contracts)
        row["open_ended_count"] = sum(not r["end_date"] for r, _ in contracts)
        if len(contracts) > 1:
            row["start_date"] = min(start for _, start in contracts)
            row["end_date"] = None if row["open_ended_count"] else max(
                r["end_date"] for r, _ in contracts
            )
            # Count full billing months, exactly as the pool revenue report does.
            # For an indefinite contract, use a finite 12-month forecast window.
            window_start = month_number(today)
            if row["open_ended_count"] and not any(
                    month_number(start) <= window_start + 11
                    and (not r["end_date"] or month_number(r["end_date"]) >= window_start)
                    for r, start in contracts
            ):
                window_start = min(month_number(start) for r, start in contracts if not r["end_date"])
            total = Decimal("0.00")
            months = 0
            for contract, start in contracts:
                first = month_number(start)
                last = month_number(contract["end_date"]) if contract["end_date"] else window_start + 11
                if row["open_ended_count"]:
                    first = max(first, window_start)
                    last = min(last, window_start + 11)
                count = max(0, last - first + 1)
                total += Decimal(contract["price"]) * count
                months += count
            if months:
                row["price"] = (total / months).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                row["average_months"] = months
                row["average_is_forecast"] = bool(row["open_ended_count"])
        result.append(row)
    return result


def _pool_subscriptions_pdf(records, params):
    greek = params.get("language") == "el"
    t = lambda en, el: el if greek else en
    query = params.get("query", "")
    records = [r for r in records if _pricing_search(r["house__name"], query)]

    def display(value):
        return value.strftime("%d/%m/%Y") if value else "—"

    from decimal import Decimal
    def display_price(r):
        value = f"€{Decimal(r['price']):,.2f}"
        if r.get("average_months"):
            value += "\n" + t("Avg.", "Μ.Ο.") + f" · {r['average_months']} " + t("months", "μήνες")
            if r.get("average_is_forecast"):
                value += " · " + t("12-month forecast", "12μηνη πρόβλεψη")
        return value

    rows = [[r["house__name"] + (" (" + t("Plot", "Οικόπεδο") + ")" if r.get("is_plot") else ""), display_price(r),
             display(r["start_date"]),
             display(r["end_date"]) if r["end_date"] else t("No end date", "Χωρίς λήξη")] for r in records]
    subtitle = (
            str(sum(r.get("contract_count", 1) for r in records)) + " " + t("contracts", "συμβόλαια") + "   |   " +
            str(len({r["house_id"] for r in records})) + " " + t("villas / plots", "βίλες / οικόπεδα") + "   |   " +
            str(sum(r.get("open_ended_count", int(not r["end_date"])) for r in records)) + " " + t(
        "open-ended contracts", "συμβόλαια χωρίς λήξη") +
            "\n" + t("Includes all customers, including confidential.",
                     "Περιλαμβάνονται όλοι οι πελάτες, και οι εμπιστευτικοί.")
    )
    if query.strip():
        subtitle += "\n" + t("Search", "Αναζήτηση") + ": " + query
    if not rows:
        rows = [[t("No matching pool programs", "Δεν βρέθηκαν προγράμματα πισίνας"), "—", "—", "—"]]
    return _pricing_pdf(t("Pool subscriptions", "Συνδρομές πισίνας"), subtitle,
                        [t("Villa / plot", "Βίλα / οικόπεδο"), t("Monthly subscription", "Μηνιαία συνδρομή"),
                         t("Start date", "Ημερομηνία έναρξης"), t("End date", "Ημερομηνία λήξης")],
                        rows, [0.40, 0.23, 0.185, 0.185], "pool-subscriptions.pdf", greek)


class DepartmentViewSet(BaseModelViewSet):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    search_fields = ["name", "description"]
    ordering_fields = ["name"]

    @action(detail=False, methods=["get"], url_path="monthly-program-pricing")
    def monthly_program_pricing(self, request):
        """Customer contract pricing for the Departments table, including confidential villas."""
        programs = VillaProgram.objects.filter(
            house__is_company_property=False, house__customer__isnull=False,
        ).select_related("house__customer").order_by("house__customer__name", "house__name", "program_type",
                                                     "start_date", "pk")
        records = [
            {
                "id": program.pk,
                "customer_id": program.house.customer_id,
                "customer_name": program.house.customer.name,
                "house_name": program.house.name,
                "program_type": program.program_type,
                "price": str(program.price),
                "start_date": program.start_date or timezone.localdate(program.house.created_at),
                "end_date": program.end_date,
            }
            for program in programs
        ]
        records.extend({
                           "id": f"plot-{program.pk}",
                           "customer_id": f"plot-{program.group_id}",
                           "customer_name": program.group.name,
                           "house_name": program.group.name,
                           "program_type": program.program_type,
                           "price": str(program.price),
                           "start_date": program.start_date,
                           "end_date": program.end_date,
                           "is_plot": True,
                       } for program in GroupedVillaProgram.objects.select_related("group").all())
        if request.query_params.get("output") == "pdf":
            return _department_pricing_pdf(records, request.query_params)
        return Response(records, headers={"Cache-Control": "private, no-store"})


class ServiceCategoryViewSet(BaseModelViewSet):
    queryset = ServiceCategory.objects.select_related("department").all()
    serializer_class = ServiceCategorySerializer
    filterset_fields = ["department"]
    search_fields = ["name", "department__name"]
    ordering_fields = ["name"]


class VillaServicePriceViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = VillaServicePrice.objects.select_related(
        "house",
        "service",
        "service__department",
    ).all()
    serializer_class = VillaServicePriceSerializer
    filterset_fields = ["house", "service"]
    ordering_fields = ["hourly_price"]


class EmployeeGroupViewSet(viewsets.ReadOnlyModelViewSet):
    """Active employee selection templates; managed exclusively in Django Admin."""
    permission_classes = [BusinessAccess]
    queryset = EmployeeGroup.objects.filter(is_active=True).prefetch_related("employees")
    serializer_class = EmployeeGroupSerializer
    search_fields = ["name"]
    ordering_fields = ["name"]


class EmployeeViewSet(BaseModelViewSet):
    queryset = Employee.objects.select_related("department").all()
    serializer_class = EmployeeSerializer
    filterset_fields = ["department", "salary_type", "is_active"]
    search_fields = ["first_name", "last_name", "email", "phone"]
    ordering_fields = ["first_name", "last_name", "hire_date"]

    @action(detail=False, methods=['get', 'post'], url_path='attendance', permission_classes=[BusinessAccess])
    def attendance(self, request):
        from datetime import date
        from django.db.models import Sum
        from .models import EmployeeAttendance
        from .serializers import EmployeeAttendanceSerializer
        payload = request.query_params if request.method == 'GET' else request.data
        if not hasattr(payload, 'get'):
            raise APIValidationError('Expected an object.')
        try:
            day = date.fromisoformat(payload.get('date', ''))
        except (ValueError, TypeError):
            raise APIValidationError({'date': 'Enter a valid date (YYYY-MM-DD).'})
        if request.method == 'POST':
            rows = payload.get('entries')
            if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
                raise APIValidationError('Submit between 1 and 500 attendance entries.')
            seen = set()
            with transaction.atomic():
                for row in rows:
                    if not isinstance(row, dict):
                        raise APIValidationError('Invalid attendance entry.')
                    try:
                        employee_id = int(row.get('employee'))
                    except (ValueError, TypeError):
                        raise APIValidationError('Invalid employee.')
                    if employee_id in seen:
                        raise APIValidationError('Duplicate employee in submission.')
                    seen.add(employee_id)
                employees = {e.pk: e for e in Employee.objects.select_for_update().filter(pk__in=seen).order_by('pk')}
                for row in rows:
                    employee_id = int(row['employee'])
                    employee = employees.get(employee_id)
                    existing = EmployeeAttendance.objects.filter(employee_id=employee_id, date=day).first()
                    if employee is None or (not employee.is_active and existing is None):
                        raise APIValidationError({'employee': f'Employee {employee_id} is unavailable.'})
                    data = {k: row[k] for k in ('status', 'hours', 'notes') if k in row}
                    data.update(employee=employee_id, date=day.isoformat())
                    serializer = EmployeeAttendanceSerializer(existing, data=data,
                                                              context=self.get_serializer_context())
                    serializer.is_valid(raise_exception=True)
                    serializer.save()
        records = {r.employee_id: r for r in EmployeeAttendance.objects.filter(date=day).select_related('employee')}
        from django.db.models import Q
        employees = Employee.objects.filter(Q(is_active=True) | Q(pk__in=records)).order_by('last_name', 'first_name',
                                                                                            'pk')
        totals = dict(
            WorkEntry.objects.filter(work_date=day).values('employee_id').annotate(total=Sum('hours')).values_list(
                'employee_id', 'total'))
        return Response({'date': day.isoformat(), 'entries': [
            {'employee': e.pk, 'employee_name': str(e),
             'salary_type': records[e.pk].salary_type if e.pk in records else e.salary_type,
             'suggested_hours': str(totals.get(e.pk, 0)),
             'attendance': EmployeeAttendanceSerializer(records[e.pk]).data if e.pk in records else None}
            for e in employees if e.pk in records or not e.hire_date or e.hire_date <= day
        ]})

    @action(detail=False, methods=['get'], url_path='attendance-month', permission_classes=[BusinessAccess])
    def attendance_month(self, request):
        from datetime import date
        from calendar import monthrange
        from .models import EmployeeAttendance
        from .serializers import EmployeeAttendanceSerializer
        try:
            start = date.fromisoformat(request.query_params.get('month', '') + '-01')
            end = start.replace(day=monthrange(start.year, start.month)[1])
        except (ValueError, TypeError):
            raise APIValidationError({'month': 'Enter a valid month (YYYY-MM).'})
        records = EmployeeAttendance.objects.filter(date__range=(start, end)).select_related('employee')
        return Response({'month': start.strftime('%Y-%m'), 'days': end.day,
                         'entries': EmployeeAttendanceSerializer(records, many=True).data})


from rest_framework.response import Response
from rest_framework import status


class WorkEntryViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential', 'special_project__house__customer__is_confidential',
                          'extra_check__house__customer__is_confidential')

    @action(detail=False, methods=["get"], url_path="daily-report", permission_classes=[BusinessAccess])
    def daily_report(self, request):
        from datetime import date
        from django.utils import timezone
        from rest_framework.response import Response
        from .daily_report import daily_report
        try:
            day = date.fromisoformat(request.query_params.get("date", timezone.localdate().isoformat()))
        except ValueError:
            raise APIValidationError("Invalid report date.")
        if day > timezone.localdate():
            raise APIValidationError("Report date cannot be in the future.")
        return Response(daily_report(day))

    @action(detail=False, methods=["post"], url_path="extra-check")
    def create_extra_check(self, request):
        return self._create_extra_check(request.data)

    def _create_extra_check(self, incoming):
        """Create one flat-fee check and all its employee entries atomically."""
        from .signals import batch_financial_refresh
        if not isinstance(incoming, dict):
            raise APIValidationError("Submit a check and its work entries.")
        check_data = incoming.get("check")
        entries = incoming.get("entries")
        if not isinstance(check_data, dict) or not isinstance(entries, list) or not 1 <= len(entries) <= 50:
            raise APIValidationError("Submit a check and between 1 and 50 work entries.")
        if any(not isinstance(row, dict) for row in entries):
            raise APIValidationError("Invalid work entry.")
        check_serializer = ExtraCheckSerializer(data=check_data, context=self.get_serializer_context())
        check_serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic(), batch_financial_refresh():
                check = check_serializer.save()
                rows = []
                for row in entries:
                    data = dict(row)
                    data.pop("service", None)
                    data.update(extra_check=check.pk, special_project=None, house=check.house_id,
                                work_date=check.check_date.isoformat(), ownership="customer", additional_charges="0.00")
                    rows.append(data)
                serializer = self.get_serializer(data=rows, many=True)
                serializer.is_valid(raise_exception=True)
                employees = [row["employee"].pk for row in serializer.validated_data]
                if len(employees) != len(set(employees)):
                    raise APIValidationError("Each employee may appear only once per check submission.")
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response({"check": check_serializer.data, "entries": serializer.data}, status=201)

    def _create_grouped_batch(self, incoming):
        from .signals import batch_financial_refresh
        from rest_framework import serializers
        from decimal import Decimal
        from uuid import uuid4

        class GroupInput(serializers.Serializer):
            grouped_villa = serializers.IntegerField(min_value=1)
            grouped_as_normal = serializers.BooleanField(default=False)
            entries = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=50)
            special_fee = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0'),
                                                   required=False)

        def split(amount, weights):
            units = int(amount * 100)
            exact = [Decimal(units) * w / sum(weights) for w in weights]
            parts = [int(x) for x in exact]
            order = sorted(range(len(parts)), key=lambda i: exact[i] - parts[i], reverse=True)
            for i in order[:units - sum(parts)]:
                parts[i] += 1
            return [Decimal(p) / 100 for p in parts]

        payload = GroupInput(data=incoming)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        fee = data.get('special_fee')
        with transaction.atomic(), batch_financial_refresh():
            group = GroupedVilla.objects.select_for_update().filter(pk=data['grouped_villa']).first()
            if group is None:
                raise APIValidationError({'grouped_villa': 'Select an existing villa group.'})
            members = list(group.members.select_related('house__customer').order_by('pk'))
            weights = [m.xiliosta for m in members]
            if not members or any(w <= 0 for w in weights) or sum(weights) != 1000:
                raise APIValidationError({'grouped_villa': 'Group xiliosta must total 1000.'})
            if any(m.house.customer_id and m.house.customer.is_confidential for m in members):
                raise APIValidationError({'grouped_villa': 'This group is unavailable.'})
            if len(members) * len(data['entries']) > 500:
                raise APIValidationError('Maximum 500 allocated entries per job.')
            source = []
            for row in data['entries']:
                if row.get('special_project') or row.get('extra_check') or row.get('ownership',
                                                                                   'customer') != 'customer':
                    raise APIValidationError('Grouped villas support ordinary customer work only.')
                if fee is None and (row.get('is_special') or row.get('special_fee') is not None):
                    raise APIValidationError('Submit one agreed special_fee for the whole job.')
                source.append(dict(row, house=members[0].house_id, ownership='customer',
                                   is_special=fee is not None, special_fee='0.00' if fee is not None else None))
            original = self.get_serializer(data=source, many=True)
            original.is_valid(raise_exception=True)
            rows = original.validated_data
            first = rows[0]
            if any(r['service'] != first['service'] or r['work_date'] != first['work_date'] for r in rows):
                raise APIValidationError('A grouped job must share the same service and date.')
            if len({r['employee'].pk for r in rows}) != len(rows):
                raise APIValidationError('Each employee may appear only once per job.')
            if fee is None:
                rates = dict(VillaServicePrice.objects.filter(house_id__in=[m.house_id for m in members],
                                                              service=first['service']).values_list('house_id',
                                                                                                    'hourly_price'))
                if len(rates) != len(members) or len(set(rates.values())) != 1:
                    raise APIValidationError('All villas need the same service rate, or enter an agreed price.')
            employee_weights = [r.get('hours', Decimal('0')) for r in rows]
            employee_fees = split(fee, employee_weights if sum(employee_weights) else [Decimal(1)] * len(
                rows)) if fee is not None else [None] * len(rows)
            allocated = []
            for row, employee_fee in zip(rows, employee_fees):
                hours = split(row.get('hours', Decimal('0')), weights)
                extras = split(row.get('additional_charges', Decimal('0')), weights)
                fees = split(employee_fee, weights) if employee_fee is not None else [None] * len(members)
                for member, h, extra, share in zip(members, hours, extras, fees):
                    item = dict(row, house=member.house, hours=h, additional_charges=extra, special_fee=share)
                    allocated.append(item)
            try:
                batch_id = uuid4()
                saved = [WorkEntry.objects.create(grouped_villa=group, shared_batch_id=batch_id,
                                                  grouped_as_normal=data['grouped_as_normal'], **row)
                         for row in allocated]
            except ModelValidationError as exc:
                raise APIValidationError(getattr(exc, 'message_dict', exc.messages)) from exc
            return Response(self.get_serializer(saved, many=True).data, status=201)

    def _create_batch(self, request, incoming=None):
        from .signals import batch_financial_refresh
        from rest_framework import serializers
        from decimal import Decimal
        incoming = request.data if incoming is None else incoming
        if isinstance(incoming, dict) and "grouped_villa" in incoming:
            return self._create_grouped_batch(incoming)
        group_fee = None
        if isinstance(incoming, dict):
            class GroupInput(serializers.Serializer):
                entries = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=50)
                special_fee = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"))

            payload = GroupInput(data=incoming)
            payload.is_valid(raise_exception=True)
            incoming = payload.validated_data["entries"]
            group_fee = payload.validated_data["special_fee"]
        if not isinstance(incoming, list) or not 1 <= len(incoming) <= 50 or any(
                not isinstance(row, dict) for row in incoming):
            raise APIValidationError("Submit between 1 and 50 work entries.")
        if group_fee is not None:
            incoming = [dict(row, is_special=True, special_fee="0.00") for row in incoming]
        serializer = self.get_serializer(data=incoming, many=True)
        serializer.is_valid(raise_exception=True)
        rows = serializer.validated_data
        if group_fee is not None:
            first = rows[0]
            if any(any(row.get(key) != first.get(key) for key in ("house", "service", "work_date", "ownership")) for row
                   in rows):
                raise APIValidationError("A flat-fee group must share the same villa, service and work date.")
            employees = [row["employee"].pk for row in rows]
            if len(set(employees)) != len(employees):
                raise APIValidationError("Each employee may appear only once per flat-fee job.")
            weights = [row.get("hours", Decimal("0")) for row in rows]
            if not sum(weights):
                weights = [Decimal(1)] * len(rows)
            cents = int(group_fee * 100)
            total_weight = sum(weights)
            exact = [Decimal(cents) * weight / total_weight for weight in weights]
            shares = [int(value) for value in exact]
            order = sorted(range(len(rows)), key=lambda i: exact[i] - shares[i], reverse=True)
            for i in order[:cents - sum(shares)]:
                shares[i] += 1
            for row, share in zip(rows, shares):
                row["special_fee"] = Decimal(share) / 100
        elif len(rows) > 1 and any(row.get("is_special") for row in rows):
            raise APIValidationError("Submit one group special_fee with entries for a flat-fee group.")
        try:
            with transaction.atomic(), batch_financial_refresh():
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response(serializer.data, status=201)

    @action(detail=False, methods=["post"], url_path="multi-job")
    def multi_job(self, request):
        """Save several independent jobs, each with its own pricing, together."""
        from .signals import batch_financial_refresh
        jobs = request.data.get("jobs") if isinstance(request.data, dict) else None
        if not isinstance(jobs, list) or not 1 <= len(jobs) <= 50:
            raise APIValidationError("Submit between 1 and 50 jobs.")
        count = 0
        for job in jobs:
            if not isinstance(job, dict) or job.get("kind") not in ("work", "extra"):
                raise APIValidationError("Invalid job type.")
            payload = job.get("payload")
            rows = payload.get("entries") if isinstance(payload, dict) else payload
            if not isinstance(rows, list) or not 1 <= len(rows) <= 50:
                raise APIValidationError("Each job needs between 1 and 50 employee entries.")
            count += len(rows)
        if count > 500:
            raise APIValidationError("Maximum 500 employee entries per submission.")
        results = []
        with transaction.atomic(), batch_financial_refresh():
            for index, job in enumerate(jobs):
                try:
                    if job["kind"] == "extra":
                        result = self._create_extra_check(job["payload"])
                    else:
                        result = self._create_batch(request, job["payload"])
                    results.append(result.data)
                except APIValidationError as exc:
                    raise APIValidationError({"job": index + 1, "errors": exc.detail}) from exc
        return Response({"count": len(results), "jobs": results}, status=201)

    @action(detail=False, methods=["post"])
    def batch(self, request):
        return self._create_batch(request)

    queryset = WorkEntry.objects.select_related(
        "employee",
        "house",
        "service",
        "service__department",
        "special_project",
        "extra_check",
    ).all()

    serializer_class = WorkEntrySerializer

    filterset_fields = [
        "ownership",
        "house",
        "house__customer",
        "employee",
        "service",
        "service__department",
        "work_date",
        "special_project",
        "extra_check",
        "is_special",
    ]

    search_fields = [
        "employee__first_name",
        "employee__last_name",
        "house__name",
        "service__name",
        "special_project__title",
        "extra_check__title",
        "description",
    ]

    ordering_fields = [
        "work_date",
        "hours",
        "employee_cost",
        "customer_charge",
    ]

    def create(self, request, *args, **kwargs):
        if isinstance(request.data, list):
            return self._create_batch(request)
        many = False

        serializer = self.get_serializer(
            data=request.data,
            many=many
        )

        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)

        headers = self.get_success_headers(serializer.data)

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
            headers=headers
        )


from rest_framework import viewsets
from .permissions import BusinessAccess, TechnicianReadAccess, TechnicianEntryAccess, is_technician

from .models import Supplier, SupplierPayment, CustomerPayment

from .serializers import (
    SupplierSerializer,
    SupplierPaymentSerializer,
    CustomerPaymentSerializer,
)


class SupplierViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Supplier.objects.all().order_by("name")
    serializer_class = SupplierSerializer
    permission_classes = [BusinessAccess]


class SupplierPaymentViewSet(ConfidentialListMixin, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    confidential_paths = ('invoice__house__customer__is_confidential',
                          'invoice__special_project__house__customer__is_confidential')

    def get_queryset(self):
        if self.request.query_params.get("scope") == "supplier-ledger" and not is_technician(
                self.request.user) and self.action == "list":
            return self.queryset.all()
        return super().get_queryset()

    def perform_create(self, serializer):
        if not self.request.user.has_perm("core.add_supplierpayment"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You do not have permission to add payments.")
        try:
            with transaction.atomic():
                invoice = serializer.validated_data.get("invoice")
                if invoice is not None and (
                        self.request.query_params.get("scope") != "supplier-ledger" or is_technician(
                        self.request.user)) and not Invoice.objects.filter(pk=invoice.pk).exclude(
                        house__customer__is_confidential=True
                ).exclude(special_project__house__customer__is_confidential=True).exists():
                    raise APIValidationError({"invoice": "Select an accessible invoice."})
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    queryset = (
        SupplierPayment.objects
        .select_related("supplier", "invoice__house__customer")
        .all()
        .order_by("-payment_date", "-id")
    )
    serializer_class = SupplierPaymentSerializer
    permission_classes = [BusinessAccess]
    filterset_fields = {"supplier": ["exact"], "invoice": ["exact", "isnull"], "payment_date": ["exact"]}
    search_fields = ["supplier__name", "invoice__invoice_number", "reference", "notes"]
    ordering_fields = ["payment_date", "amount"]

    @action(detail=False, methods=["post"], url_path="bulk-pay")
    def bulk_pay(self, request):
        """Settle selected outstanding invoices in one atomic operation."""
        from decimal import Decimal
        from django.db.models import Sum
        from rest_framework import serializers
        from rest_framework.exceptions import PermissionDenied
        from uuid import uuid4

        if not request.user.has_perm("core.add_supplierpayment"):
            raise PermissionDenied("You do not have permission to add payments.")

        class BulkPaymentInput(serializers.Serializer):
            supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all())
            invoice_ids = serializers.ListField(
                child=serializers.IntegerField(min_value=1), min_length=1, max_length=500
            )
            payment_date = serializers.DateField()
            notes = serializers.CharField(required=False, allow_blank=True, default="")
            receipt = serializers.FileField(required=False,
                                            validators=SupplierPayment._meta.get_field("receipt").validators)

        incoming = request.data
        if hasattr(incoming, "getlist"):
            incoming = {**{key: incoming.get(key) for key in incoming.keys()},
                        "invoice_ids": incoming.getlist("invoice_ids")}
        payload = BulkPaymentInput(data=incoming)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        ids = data["invoice_ids"]
        if len(ids) != len(set(ids)):
            raise APIValidationError({"invoice_ids": "Duplicate invoices are not allowed."})
        batch = uuid4().hex
        payments = []
        total = Decimal("0.00")
        try:
            with transaction.atomic():
                invoice_query = Invoice.objects.select_for_update(of=("self",)).filter(
                    pk__in=ids, supplier=data["supplier"]
                )
                if request.query_params.get("scope") != "supplier-ledger" or is_technician(request.user):
                    invoice_query = invoice_query.exclude(house__customer__is_confidential=True).exclude(
                        special_project__house__customer__is_confidential=True)
                invoices = list(invoice_query.order_by("pk"))
                if len(invoices) != len(ids):
                    raise APIValidationError({"invoice_ids": "Select accessible invoices belonging to this supplier."})
                for invoice in invoices:
                    paid = SupplierPayment.objects.filter(invoice=invoice).aggregate(
                        total=Sum("amount")
                    )["total"] or Decimal("0.00")
                    outstanding = invoice.amount - paid
                    if outstanding <= 0:
                        raise APIValidationError(
                            {"invoice_ids": f"Invoice {invoice.invoice_number} has no outstanding balance."})
                    payment = SupplierPayment.objects.create(
                        supplier=data["supplier"], invoice=invoice,
                        payment_date=data["payment_date"], amount=outstanding,
                        notes=f"Bulk payment {batch}\n{data['notes']}".strip(),
                        receipt=(payments[0].receipt.name if payments and payments[0].receipt else data.get(
                            "receipt") if not payments else None),
                    )
                    payments.append(payment)
                    total += outstanding
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response({
            "batch": batch, "total": str(total), "count": len(payments),
            "payments": self.get_serializer(payments, many=True).data,
        }, status=201)


class CustomerPaymentViewSet(ConfidentialListMixin, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    confidential_paths = ('customer__is_confidential', 'invoice__house__customer__is_confidential',
                          'invoice__special_project__house__customer__is_confidential')

    def perform_create(self, serializer):
        if not self.request.user.has_perm("core.add_customerpayment"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You do not have permission to add payments.")
        try:
            with transaction.atomic():
                customer = serializer.validated_data["customer"]
                if customer.is_confidential:
                    raise APIValidationError({"customer": "Select an accessible customer."})
                if serializer.validated_data.get("invoice") is not None:
                    raise APIValidationError({"invoice": "Register a general customer payment without an invoice."})
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    queryset = (
        CustomerPayment.objects
        .select_related("customer", "invoice")
        .all()
        .order_by("-payment_date", "-id")
    )
    serializer_class = CustomerPaymentSerializer
    permission_classes = [BusinessAccess]
    filterset_fields = {"customer": ["exact"], "invoice": ["exact", "isnull"], "payment_date": ["exact"]}
    search_fields = ["customer__name", "invoice__invoice_number", "reference", "notes"]
    ordering_fields = ["payment_date", "amount"]


class InvoiceViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential', 'special_project__house__customer__is_confidential')

    def get_queryset(self):
        if self.request.query_params.get("scope") == "supplier-ledger" and not is_technician(
                self.request.user) and self.action == "list":
            return self.queryset.all()
        return super().get_queryset()

    queryset = Invoice.objects.select_related(
        "department", "house__customer", "supplier",
        "special_project__house__customer",
    ).all()
    serializer_class = InvoiceSerializer
    filterset_fields = ["ownership", "department", "house", "house__customer", "supplier", "invoice_date",
                        "special_project", "project_cost_type"]
    search_fields = ["supplier__name", "invoice_number", "description", "house__name", "house__customer__name",
                     "special_project__title", "special_project__house__name", "special_project__house__customer__name"]
    ordering_fields = ["invoice_date", "amount", "supplier"]

    @action(detail=False, methods=['post'], url_path='grouped')
    def create_grouped(self, request):
        saved_files = []
        try:
            with transaction.atomic():
                invoices = create_grouped_invoice_records(request.data, request.FILES.get('attachment'),
                                                          self.get_serializer_context(), saved_files)
                result = self.get_serializer(invoices, many=True).data
        except Exception:
            for storage, name in saved_files:
                storage.delete(name)
            raise
        return Response(result, status=201)


def create_grouped_invoice_records(data_in, attachment, context, saved_files):
    from decimal import Decimal
    from uuid import uuid4
    from django.db import IntegrityError
    from rest_framework import serializers
    from .signals import batch_financial_refresh

    group_id = serializers.IntegerField(min_value=1).run_validation(data_in.get('grouped_villa'))
    grouped_as_normal = serializers.BooleanField().run_validation(data_in.get('grouped_as_normal', False))
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0')).run_validation(
        data_in.get('amount'))
    number = serializers.CharField(max_length=99).run_validation(data_in.get('invoice_number'))
    supplier_id = serializers.IntegerField(min_value=1).run_validation(data_in.get('supplier'))
    if data_in.get('special_project') not in (None, '', 'null'):
        raise APIValidationError({'special_project': 'Grouped invoices cannot be linked to a special project.'})

    def suffix(index):
        result = ''
        while index:
            index, remainder = divmod(index - 1, 26)
            result = chr(97 + remainder) + result
        return result

    try:
        with transaction.atomic(), batch_financial_refresh():
            group = GroupedVilla.objects.select_for_update().filter(pk=group_id).first()
            if group is None:
                raise APIValidationError({'grouped_villa': 'Select an existing villa group.'})
            members = list(group.members.select_related('house__customer').order_by('pk'))
            weights = [member.xiliosta for member in members]
            if not weights or any(w <= 0 for w in weights) or sum(weights) != Decimal('1000'):
                raise APIValidationError({'grouped_villa': 'Group allocations must total 1000.'})
            if any(not m.house.customer_id or m.house.is_company_property or m.house.customer.is_confidential for m in
                   members):
                raise APIValidationError({'grouped_villa': 'Select a group of accessible customer villas.'})
            units = int(amount * 100)
            exact = [Decimal(units) * w / 1000 for w in weights]
            parts = [int(x) for x in exact]
            order = sorted(range(len(parts)), key=lambda i: exact[i] - parts[i], reverse=True)
            for i in order[:units - sum(parts)]:
                parts[i] += 1
            numbers = [number + suffix(i + 1) for i in range(len(members))]
            if any(len(n) > 100 for n in numbers):
                raise APIValidationError({'invoice_number': 'Invoice number is too long for the group suffix.'})
            if Invoice.objects.filter(supplier_id=supplier_id, invoice_number__in=[number, *numbers]).exists():
                raise APIValidationError(
                    {'invoice_number': 'An invoice with this number or one of its allocations already exists.'})
            rows = []
            for i, member in enumerate(members):
                data = {key: data_in[key] for key in ('department', 'invoice_date', 'description') if key in data_in}
                data.update(supplier=supplier_id, ownership='customer', house=member.house_id,
                            invoice_number=numbers[i], amount=str(Decimal(parts[i]) / 100))
                if attachment is not None:
                    data['attachment'] = attachment
                serializer = InvoiceSerializer(data=data, context=context)
                serializer.is_valid(raise_exception=True)
                rows.append(serializer)
            batch_id = uuid4()
            for serializer in rows:
                upload = serializer.validated_data.get('attachment')
                if upload is not None:
                    upload.seek(0)
                serializer.save(grouped_villa=group, shared_batch_id=batch_id, grouped_as_normal=grouped_as_normal)
                attachment = serializer.instance.attachment
                if attachment:
                    saved_files.append((attachment.storage, attachment.name))
            result = [serializer.instance for serializer in rows]
    except Exception as exc:
        if isinstance(exc, IntegrityError):
            raise APIValidationError(
                {'invoice_number': 'An invoice allocation conflicts with an existing record.'}) from exc
        raise
    return result


class DepartmentCostViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = DepartmentCost.objects.select_related(
        "department",
        "house",
    ).all()
    serializer_class = DepartmentCostSerializer
    filterset_fields = ["department", "house", "cost_date"]
    search_fields = ["description", "notes"]
    ordering_fields = ["cost_date", "amount"]


class VillaFinancialSummaryViewSet(ConfidentialListMixin, viewsets.ReadOnlyModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    permission_classes = [BusinessAccess]
    queryset = VillaFinancialSummary.objects.select_related("house").all()
    serializer_class = VillaFinancialSummarySerializer
    filterset_fields = ["house", "period_type", "period_start"]
    ordering_fields = ["period_start", "period_type", "gross_margin"]


class DepartmentFinancialSummaryViewSet(ConfidentialListMixin, viewsets.ReadOnlyModelViewSet):
    def get_queryset(self):
        queryset = super().get_queryset()
        if Customer.objects.filter(is_confidential=True).exists():
            queryset = queryset.filter(house__isnull=False)
        return queryset

    confidential_paths = ('house__customer__is_confidential',)
    permission_classes = [BusinessAccess]
    queryset = DepartmentFinancialSummary.objects.select_related(
        "department",
        "house",
    ).all()
    serializer_class = DepartmentFinancialSummarySerializer
    filterset_fields = [
        "department",
        "house",
        "period_type",
        "period_start",
    ]
    ordering_fields = ["period_start", "period_type", "gross_margin"]


from datetime import timedelta

from django.db.models import Max
from django.utils import timezone
from rest_framework.views import APIView

from .models import (
    HouseInspection,
    HouseWaterReading,
    HouseWaterTankReading,
)

from .serializers import HouseInspectionSerializer


class HouseInspectionViewSet(BaseModelViewSet):
    permission_classes = [TechnicianEntryAccess]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_queryset(self):
        qs = super().get_queryset()
        if is_technician(self.request.user):
            qs = qs.filter(house__is_company_property=False, house__customer__isnull=False)
        return qs

    def perform_create(self, serializer):
        if is_technician(self.request.user):
            house = serializer.validated_data['house']
            if house.is_company_property or not house.customer_id:
                raise APIValidationError({'house': 'Select a customer villa.'})
            try:
                serializer.save(checked_by=self.request.user.get_username())
            except ModelValidationError as exc:
                raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        else:
            super().perform_create(serializer)

    @action(detail=False, methods=["post"], url_path="batch")
    def batch(self, request):
        """Register several house inspections in a single transaction."""
        rows = request.data
        if request.content_type.startswith("multipart/form-data"):
            import json
            try:
                rows = json.loads(request.data.get("rows", ""))
            except (ValueError, TypeError):
                raise APIValidationError("Invalid inspection rows.")
            if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
                for index, row in enumerate(rows):
                    row["attachment_files"] = request.FILES.getlist(f"files_{index}")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 50 or any(not isinstance(row, dict) for row in rows):
            raise APIValidationError("Submit between 1 and 50 inspections.")
        serializers = []
        seen = set()
        for index, row in enumerate(rows):
            serializer = self.get_serializer(data=row)
            try:
                serializer.is_valid(raise_exception=True)
            except APIValidationError as exc:
                raise APIValidationError({"check": index + 1, "errors": exc.detail}) from exc
            house = serializer.validated_data["house"]
            key = (house.pk, serializer.validated_data.get("inspection_date"))
            if key in seen:
                raise APIValidationError({"check": index + 1, "errors": "Duplicate villa and inspection time."})
            seen.add(key)
            serializers.append(serializer)
        with transaction.atomic():
            for index, serializer in enumerate(serializers):
                try:
                    self.perform_create(serializer)
                except APIValidationError as exc:
                    raise APIValidationError({"check": index + 1, "errors": exc.detail}) from exc
        return Response([serializer.data for serializer in serializers], status=201)

    @action(detail=True, methods=["post"], permission_classes=[BusinessAccess], url_path="review")
    def review(self, request, pk=None):
        from rest_framework.exceptions import PermissionDenied
        if is_technician(request.user):
            raise PermissionDenied("Only managers can review inspections.")
        with transaction.atomic():
            inspection = HouseInspection.objects.select_for_update().get(pk=self.get_object().pk)
            if inspection.condition not in ("attention", "urgent"):
                raise APIValidationError("Only problematic inspections can be reviewed.")
            if inspection.reviewed_at is None:
                inspection.reviewed_at = timezone.now()
                inspection.reviewed_by = request.user.get_username()[:150]
                inspection.save(update_fields=["reviewed_at", "reviewed_by"])
        return Response(self.get_serializer(inspection).data)

    @action(detail=True, methods=["post"], permission_classes=[BusinessAccess], url_path="undo-review")
    def undo_review(self, request, pk=None):
        from rest_framework.exceptions import PermissionDenied
        if is_technician(request.user):
            raise PermissionDenied("Only managers can undo reviews.")
        with transaction.atomic():
            inspection = HouseInspection.objects.select_for_update().get(pk=self.get_object().pk)
            inspection.reviewed_at = None
            inspection.reviewed_by = ""
            inspection.save(update_fields=["reviewed_at", "reviewed_by"])
        return Response(self.get_serializer(inspection).data)

    queryset = HouseInspection.objects.select_related("house", "house__customer").prefetch_related("attachments").all()
    serializer_class = HouseInspectionSerializer

    filterset_fields = ["house", "condition"]
    search_fields = ["house__name", "checked_by", "notes"]
    ordering_fields = ["inspection_date", "created_at"]


class WeeklyChecksView(APIView):
    permission_classes = [TechnicianReadAccess]

    def get(self, request):
        now = timezone.now()
        deadline = now - timedelta(days=7)
        due_soon_cutoff = now - timedelta(days=5)

        houses = House.objects.select_related("customer").filter(is_company_property=False, customer__isnull=False)

        municipal_dates = dict(
            HouseWaterReading.objects.filter(reading_date__lte=now).values("house_id")
            .annotate(last_date=Max("reading_date"))
            .values_list("house_id", "last_date")
        )

        tank_dates = dict(
            HouseWaterTankReading.objects.filter(reading_date__lte=now).values("tank__house_id")
            .annotate(last_date=Max("reading_date"))
            .values_list("tank__house_id", "last_date")
        )

        inspection_dates = dict(
            HouseInspection.objects
            .filter(inspection_date__lte=now)
            .values("house_id")
            .annotate(last_date=Max("inspection_date"))
            .values_list("house_id", "last_date")
        )

        results = []

        for house in houses:
            municipal = municipal_dates.get(house.id)
            tank = tank_dates.get(house.id)

            water_dates = [
                value
                for value in [municipal, tank]
                if value is not None and value <= now
            ]

            last_water = max(water_dates) if water_dates else None
            last_house = inspection_dates.get(house.id)

            if last_house and last_house > now:
                last_house = None

            water_missing = (
                    last_water is None or last_water <= deadline
            )

            house_missing = (
                    last_house is None or last_house <= deadline
            )

            if water_missing or house_missing:
                status_value = "overdue"
            elif (
                    last_water <= due_soon_cutoff
                    or last_house <= due_soon_cutoff
            ):
                status_value = "due_soon"
            else:
                status_value = "complete"

            results.append({
                "house_id": house.id,
                "house_name": house.name,
                "customer_name": "" if is_technician(request.user) else house.customer.name,
                "area": house.area,
                "last_water_check": (
                    last_water.isoformat() if last_water else None
                ),
                "last_house_check": (
                    last_house.isoformat() if last_house else None
                ),
                "next_water_due": (
                    (last_water + timedelta(days=7)).isoformat()
                    if last_water else None
                ),
                "next_house_due": (
                    (last_house + timedelta(days=7)).isoformat()
                    if last_house else None
                ),
                "water_missing": water_missing,
                "house_missing": house_missing,
                "status": status_value,
            })

        status_order = {
            "overdue": 0,
            "due_soon": 1,
            "complete": 2,
        }

        results.sort(
            key=lambda item: (
                status_order[item["status"]],
                min(item["last_house_check"] or "", item["last_water_check"] or ""),
                item["house_name"].lower(),
            )
        )

        return Response({
            "summary": {
                "total": len(results),
                "complete": sum(
                    item["status"] == "complete"
                    for item in results
                ),
                "due_soon": sum(
                    item["status"] == "due_soon"
                    for item in results
                ),
                "overdue": sum(
                    item["status"] == "overdue"
                    for item in results
                ),
            },
            "results": results,
        })


from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser

from .models import ImportantJobReminder
from .serializers import ImportantJobReminderSerializer


class ImportantJobReminderViewSet(
    viewsets.ModelViewSet
):
    serializer_class = ImportantJobReminderSerializer

    permission_classes = [BusinessAccess, IsAdminUser]

    def get_queryset(self):

        queryset = (
            ImportantJobReminder.objects
            .select_related("customer")
        )

        completed = self.request.query_params.get(
            "completed",
            "false",
        )

        if completed == "false":

            queryset = queryset.filter(
                completed=False
            ).order_by(
                "deadline",
                "id",
            )

        elif completed == "true":

            queryset = queryset.filter(
                completed=True
            ).order_by(
                "-completed_at",
                "-id",
            )

        else:

            queryset = queryset.order_by(
                "completed",
                "deadline",
                "id",
            )

        return queryset

    def get_object(self):

        # Allow completed jobs to be reopened,
        # even when the default list shows pending jobs.

        from django.shortcuts import get_object_or_404

        obj = get_object_or_404(
            ImportantJobReminder.objects.select_related(
                "customer"
            ),
            pk=self.kwargs["pk"],
        )

        self.check_object_permissions(
            self.request,
            obj,
        )

        return obj

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):

        job = self.get_object()

        job.completed = True
        job.save()

        return Response(
            self.get_serializer(job).data
        )

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):

        job = self.get_object()

        job.completed = False
        job.save()

        return Response(
            self.get_serializer(job).data
        )


from rest_framework import viewsets, filters
from rest_framework.permissions import IsAdminUser

from .models import Company_Gas
from .serializers import CompanyGasSerializer


def company_gas_pdf(month):
    from datetime import timedelta
    from decimal import Decimal
    from .customer_statement_export import _period_bounds
    start, end = _period_bounds(month)
    previous = (start - timedelta(days=1)).replace(day=1)

    def money(value):
        return f"{value:,.2f} €".translate(str.maketrans(",.", ".,"))

    employees = {}
    totals = [Decimal(0), Decimal(0)]
    records = [[], []]
    purchases = Company_Gas.objects.filter(date__gte=previous, date__lt=end).select_related(
        "employee").order_by("date", "employee__last_name", "employee__first_name", "pk")
    for purchase in purchases:
        emp = purchase.employee
        name = f"{emp.first_name} {emp.last_name}".strip()
        values = employees.setdefault((emp.last_name or "", emp.first_name or "", emp.pk),
                                      [name, Decimal(0), Decimal(0)])
        i = int(purchase.date >= start)
        values[i + 1] += purchase.price_total
        totals[i] += purchase.price_total
        records[i].append([name, purchase.date.strftime("%d/%m/%Y"), money(purchase.price_total)])
    rows = [[name, money(a), money(b), money(a + b)] for _, (name, a, b) in sorted(employees.items())]
    rows.append(["Σύνολο", money(totals[0]), money(totals[1]), money(sum(totals))])
    details = []
    for i, period in enumerate((previous, start)):
        if not records[i]:
            records[i].append(["Δεν υπάρχουν εγγραφές", "", ""])
        records[i].append(["Σύνολο μήνα", "", money(totals[i])])
        details.append((f"Αναλυτικές αγορές · {period:%m/%Y}",
                        ["Εργαζόμενος", "Ημερομηνία", "Ποσό"], records[i]))
    return _pricing_pdf("Εταιρικά καύσιμα", f"Paros Katoikia  |  {previous:%m/%Y} – {start:%m/%Y}",
                        ["Εργαζόμενος", previous.strftime("%m/%Y"), start.strftime("%m/%Y"), "Σύνολο"],
                        rows, [.40, .20, .20, .20], f"Company_Gas_{month}.pdf", greek=True, total_row=True,
                        details=details)


class CompanyGasViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):

    @action(detail=False, methods=["get"], url_path="report")
    def report(self, request):
        from django.core.exceptions import ValidationError
        try:
            return company_gas_pdf(request.query_params.get("month"))
        except (ValidationError, ValueError, OverflowError):
            raise APIValidationError({"month": "Use YYYY-MM."})

    serializer_class = CompanyGasSerializer

    permission_classes = [BusinessAccess, IsAdminUser]

    queryset = Company_Gas.objects.select_related(
        "employee",
        "employee__department",
    ).order_by("-date", "-id")

    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    search_fields = [
        "employee__first_name",
        "employee__last_name",
        "employee__department__name",
        "gas_type",
        "notes",
    ]

    ordering_fields = [
        "date",
        "price_total",
        "gas_type",
        "employee__last_name",
    ]

    ordering = ["-date", "-id"]

    def get_queryset(self):

        queryset = super().get_queryset()

        employee = self.request.query_params.get("employee")
        department = self.request.query_params.get("department")
        gas_type = self.request.query_params.get("gas_type")
        year = self.request.query_params.get("year")
        month = self.request.query_params.get("month")

        if employee and employee.isdigit():
            queryset = queryset.filter(employee_id=int(employee))

        if department and department.isdigit():
            queryset = queryset.filter(
                employee__department_id=int(department)
            )

        if gas_type:
            queryset = queryset.filter(gas_type=gas_type)

        if year and year.isdigit():
            queryset = queryset.filter(date__year=int(year))

        if month and month.isdigit():
            if 1 <= int(month) <= 12:
                queryset = queryset.filter(date__month=int(month))

        return queryset


from .models import IKA, IkaGift
from .serializers import IKASerializer, IkaGiftSerializer


class IKAViewSet(BaseModelViewSet):
    permission_classes = [BusinessAccess, IsAdminUser]
    queryset = IKA.objects.filter(period__isnull=False).select_related("employee")
    serializer_class = IKASerializer
    filterset_fields = ["employee", "period"]


class IkaGiftViewSet(IKAViewSet):
    queryset = IkaGift.objects.filter(period__isnull=False).select_related("employee")
    serializer_class = IkaGiftSerializer


from .models import SpecialProject
from .serializers import SpecialProjectSerializer


class SpecialProjectViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = SpecialProject.objects.select_related("house", "house__customer").all()
    serializer_class = SpecialProjectSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["house", "status", "billing_method"]
    search_fields = ["title", "house__name", "house__customer__name"]

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.get_queryset().select_for_update().get(pk=self.get_object().pk)
        return super().update(request, *args, **kwargs)


from .models import ExtraCheck
from .serializers import ExtraCheckSerializer


class ExtraCheckViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = ExtraCheck.objects.select_related("house", "house__customer").all()
    serializer_class = ExtraCheckSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["house", "house__customer", "check_date"]
    search_fields = ["title", "description", "house__name", "house__customer__name"]
    ordering_fields = ["check_date", "flat_fee", "created_at"]

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.get_queryset().select_for_update().get(pk=self.get_object().pk)
        return super().update(request, *args, **kwargs)


from .models import PendingInvoice
from .serializers import (PendingInvoiceSerializer, PendingInvoiceUploadSerializer,
                          PendingInvoiceConfirmationSerializer)


class PendingInvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin,
                            viewsets.GenericViewSet):
    permission_classes = [BusinessAccess]
    serializer_class = PendingInvoiceSerializer
    parser_classes = [JSONParser, FormParser, MultiPartParser]
    queryset = PendingInvoice.objects.filter(confirmed_at__isnull=True).order_by('created_at', 'pk')

    @action(detail=False, methods=['post'], url_path='bulk-delete')
    def bulk_delete(self, request):
        ids = request.data.get('ids') if isinstance(request.data, dict) else None
        if not isinstance(ids, list) or not ids or any(type(pk) is not int or pk <= 0 for pk in ids):
            raise APIValidationError('Select valid pending invoice IDs.')
        ids = set(ids)
        with transaction.atomic():
            rows = list(self.get_queryset().filter(
                pk__in=ids, registered_invoice__isnull=True
            ).select_for_update().order_by('pk'))
            if {row.pk for row in rows} != ids:
                raise APIValidationError('Some invoices are no longer pending. Refresh and try again.')
            for row in rows:
                self.check_object_permissions(request, row)
            # Keep source files in storage; deleting queue records must not
            # accidentally remove an attachment used elsewhere.
            self.get_queryset().filter(pk__in=ids, registered_invoice__isnull=True).delete()
        return Response({'deleted': len(rows)})

    def create(self, request):
        serializer = PendingInvoiceUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data['attachment']
        pending = PendingInvoice.objects.create(
            source=serializer.validated_data['source'], attachment=upload,
            original_filename=upload.name[:255], uploaded_by=request.user,
        )
        return Response(self.get_serializer(pending).data, status=201)

    @action(detail=True, methods=["post"])
    def recognize(self, request, pk=None):
        import logging
        import os
        from django.db import connection, models
        from django.shortcuts import get_object_or_404
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [72819453])
                    if not cursor.fetchone()[0]:
                        return Response({"detail": "OCR is busy. Retry shortly."}, status=409)
            else:
                # SQLite obtains a write lock before reading the OCR state.
                PendingInvoice.objects.filter(pk=pk, confirmed_at__isnull=True).update(
                    ocr_status=models.F("ocr_status"))
            pending = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
            self.check_object_permissions(request, pending)
            if pending.ocr_status == PendingInvoice.OCRStatus.READY:
                return Response(self.get_serializer(pending).data)
            os.environ["OMP_THREAD_LIMIT"] = "1"
            try:
                from .invoice_ocr import suggest_document
                with pending.attachment.open("rb") as original:
                    suggestions = suggest_document(original.read(20 * 1024 * 1024 + 1))
                for field in ('suggested_supplier', 'suggested_supplier_name',
                              'suggested_tax_number', 'suggested_invoice_number',
                              'suggested_invoice_date', 'suggested_amount', 'review_notes'):
                    if field in suggestions:
                        value = suggestions[field]
                        model_field = PendingInvoice._meta.get_field(field)
                        if isinstance(value, str) and model_field.max_length:
                            value = value[:model_field.max_length]
                        setattr(pending, field, value)
                pending.ocr_status = PendingInvoice.OCRStatus.READY
                pending.save()
            except Exception:
                logging.getLogger(__name__).exception('OCR failed for pending invoice %s', pending.pk)
                PendingInvoice.objects.filter(pk=pending.pk).update(
                    ocr_status=PendingInvoice.OCRStatus.FAILED,
                    review_notes='OCR unavailable. Enter invoice details manually.',
                )
                pending.refresh_from_db()
            return Response(self.get_serializer(pending).data)

    @action(detail=True, methods=['get'])
    def preview(self, request, pk=None):
        from django.http import FileResponse
        from pathlib import Path
        pending = self.get_object()
        suffix = Path(pending.attachment.name).suffix.lower()
        mime = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg',
                '.jpeg': 'image/jpeg', '.png': 'image/png'}.get(suffix, 'application/octet-stream')
        response = FileResponse(pending.attachment.open('rb'), content_type=mime,
                                filename='invoice' + suffix)
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        from django.core.files.base import ContentFile
        from django.db import IntegrityError
        from pathlib import Path
        from django.shortcuts import get_object_or_404
        if not isinstance(request.data, dict) or request.data.get('confirmed') is not True:
            raise APIValidationError('Explicit invoice confirmation is required.')
        saved_files = []
        try:
            with transaction.atomic():
                pending = get_object_or_404(PendingInvoice.objects.select_for_update(), pk=pk)
                self.check_object_permissions(request, pending)
                if pending.confirmed_at is not None:
                    raise APIValidationError('This document has already been confirmed.')
                if request.data.get('update_supplier_tax') is True:
                    import re
                    if request.data.get(
                            'company_fuel') or pending.ocr_status != PendingInvoice.OCRStatus.READY or not pending.suggested_supplier_id or str(
                            pending.suggested_supplier_id) != str(request.data.get('supplier')):
                        raise APIValidationError('Verify the OCR supplier before updating its VAT number.')
                    tax = re.sub(r'\D', '', pending.suggested_tax_number or '')
                    if len(tax) != 9 or (sum(int(tax[i]) * 2 ** (8 - i) for i in range(8)) % 11) % 10 != int(tax[-1]):
                        raise APIValidationError('Scanned Greek VAT number is invalid.')
                    suppliers = list(Supplier.objects.select_for_update().order_by('pk'))
                    supplier = next((item for item in suppliers if item.pk == pending.suggested_supplier_id), None)
                    if supplier is None:
                        raise APIValidationError('Supplier no longer exists.')
                    existing = re.sub(r'\D', '', supplier.tax_number or '')
                    if existing and existing != tax:
                        raise APIValidationError('Existing supplier VAT number conflicts with scanned VAT.')
                    if any(item.pk != supplier.pk and re.sub(r'\D', '', item.tax_number or '') == tax for item in
                           suppliers):
                        raise APIValidationError('VAT number already belongs to another supplier.')
                    if not existing:
                        supplier.tax_number = tax
                        supplier.save(update_fields=['tax_number'])
                if request.data.get('grouped_villa'):
                    if request.data.get('ownership') != 'customer' or request.data.get(
                            'company_fuel') or request.data.get('special_project') or request.data.get('house'):
                        raise APIValidationError(
                            'Grouped invoices require a normal customer invoice without an individual villa.')
                    with pending.attachment.open('rb') as original:
                        attachment = ContentFile(original.read(),
                                                 name='invoice' + Path(pending.attachment.name).suffix.lower())
                    invoices = create_grouped_invoice_records(request.data, attachment, self.get_serializer_context(),
                                                              saved_files)
                    pending.registered_invoice = invoices[0]
                    pending.confirmed_at = timezone.now()
                    pending.confirmed_by = request.user
                    pending.save(update_fields=['registered_invoice', 'confirmed_at', 'confirmed_by', 'updated_at'])
                    return Response(InvoiceSerializer(invoices, many=True, context=self.get_serializer_context()).data,
                                    status=201)
                if request.data.get('company_fuel') is True:
                    if request.data.get('ownership') != 'company' or request.data.get('special_project'):
                        raise APIValidationError('Fuel must be a company expense without a construction project.')
                    fuel_serializer = CompanyGasSerializer(data={
                        'employee': request.data.get('fuel_employee'),
                        'gas_type': request.data.get('gas_type') or 'other',
                        'price_total': request.data.get('amount'),
                        'date': request.data.get('invoice_date'),
                        'notes': ' '.join(filter(None, [
                            str(request.data.get('description') or ''),
                            str(request.data.get('invoice_number') or ''),
                            pending.original_filename,
                        ])),
                    }, context=self.get_serializer_context())
                    fuel_serializer.is_valid(raise_exception=True)
                    suffix = Path(pending.attachment.name).suffix.lower()
                    with pending.attachment.open('rb') as original:
                        if suffix == '.pdf':
                            fuel_pdf = ContentFile(original.read(), name='fuel.pdf')
                        else:
                            from PIL import Image, ImageOps
                            from io import BytesIO
                            try:
                                with Image.open(original) as image:
                                    output = BytesIO()
                                    ImageOps.exif_transpose(image).convert('RGB').save(output, format='PDF')
                                fuel_pdf = ContentFile(output.getvalue(), name='fuel.pdf')
                            except (OSError, ValueError) as exc:
                                raise APIValidationError('Could not convert fuel receipt to PDF.') from exc
                    fuel = fuel_serializer.save(invoice_pdf=fuel_pdf)
                    pending.confirmed_at = timezone.now()
                    pending.confirmed_by = request.user
                    pending.save(update_fields=['confirmed_at', 'confirmed_by', 'updated_at'])
                    return Response(CompanyGasSerializer(fuel, context=self.get_serializer_context()).data, status=201)
                data = {key: request.data[key] for key in (
                    'supplier', 'invoice_number', 'invoice_date', 'amount', 'department',
                    'ownership', 'house', 'description', 'special_project', 'project_cost_type'
                ) if key in request.data}
                serializer = PendingInvoiceConfirmationSerializer(data=data, context=self.get_serializer_context())
                serializer.is_valid(raise_exception=True)
                with pending.attachment.open('rb') as original:
                    attachment = ContentFile(original.read(),
                                             name='invoice' + Path(pending.attachment.name).suffix.lower())
                invoice = serializer.save(attachment=attachment)
                pending.registered_invoice = invoice
                pending.confirmed_at = timezone.now()
                pending.confirmed_by = request.user
                pending.save(update_fields=['registered_invoice', 'confirmed_at', 'confirmed_by', 'updated_at'])
        except ModelValidationError as exc:
            for storage, name in saved_files:
                storage.delete(name)
            raise APIValidationError(getattr(exc, 'message_dict', exc.messages))
        except IntegrityError as exc:
            for storage, name in saved_files:
                storage.delete(name)
            raise APIValidationError(
                'Invoice could not be registered. Check for duplicate supplier and invoice number.') from exc
        except Exception:
            for storage, name in saved_files:
                storage.delete(name)
            raise
        return Response(InvoiceSerializer(invoice, context=self.get_serializer_context()).data, status=201)


from .models import GroupedVilla, GroupedVillaUtilityBill
from .serializers import GroupedVillaSerializer


class GroupedVillaViewSet(UtilityScanMixin, BaseModelViewSet):
    confidential_paths = ("members__house__customer__is_confidential",)
    queryset = GroupedVilla.objects.prefetch_related("members__house").all()
    serializer_class = GroupedVillaSerializer
    search_fields = ["name"]
    ordering_fields = ["name"]

    def _program_serializer(self, *args, **kwargs):
        from rest_framework import serializers
        from .serializers import ModelCleanSerializer

        class PlotProgramSerializer(ModelCleanSerializer):
            class Meta:
                model = GroupedVillaProgram
                fields = ("id", "program_type", "price", "start_date", "end_date")

        return PlotProgramSerializer(*args, **kwargs)

    @action(detail=True, methods=["post"], url_path="programs")
    def add_program(self, request, pk=None):
        group = self.get_object()
        # A list creates several plot contracts as one transaction.
        many = isinstance(request.data, list)
        serializer = self._program_serializer(
            data=request.data, many=many,
            **({"allow_empty": False, "max_length": 50} if many else {}),
        )
        if not serializer.is_valid():
            if many and isinstance(serializer.errors, list):
                errors = []
                for i, row in enumerate(serializer.errors, 1):
                    if row:
                        errors.append(f"Program {i}: " + "; ".join(
                            str(message) for messages in row.values() for message in messages
                        ))
                raise APIValidationError({"detail": " | ".join(errors)})
            raise APIValidationError(serializer.errors)
        try:
            with transaction.atomic():
                # Keep the entire batch all-or-nothing, including overlapping dates.
                serializer.save(group=group)
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response(serializer.data, status=201)

    @action(detail=True, methods=["put", "delete"], url_path=r"programs/(?P<program_id>[0-9]+)")
    def manage_program(self, request, pk=None, program_id=None):
        from django.shortcuts import get_object_or_404
        group = self.get_object()
        program = get_object_or_404(GroupedVillaProgram, pk=program_id, group=group)
        if request.method == "DELETE":
            program.delete()
            return Response(status=204)
        serializer = self._program_serializer(program, data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response(serializer.data)

    def _utility_serializer(self, *args, **kwargs):
        from rest_framework import serializers
        from .serializers import ModelCleanSerializer

        class UtilityBillSerializer(ModelCleanSerializer):
            has_attachment = serializers.SerializerMethodField()

            class Meta:
                model = GroupedVillaUtilityBill
                fields = ("id", "bill_type", "provider_name", "invoice_date", "invoice_number",
                          "billing_from", "billing_to", "meter_number", "supply_number",
                          "consumption", "total_amount", "invoice_pdf", "notes", "has_attachment")
                extra_kwargs = {"invoice_pdf": {"write_only": True, "required": False}}

            def get_has_attachment(self, obj):
                return bool(obj.invoice_pdf)

        return UtilityBillSerializer(*args, **kwargs)

    def _utility_visible(self, bill):
        ids = [row["house_id"] for row in bill.shares]
        return not House.objects.filter(pk__in=ids, customer__is_confidential=True).exists()

    @action(detail=True, methods=["post"], url_path="utility-bills",
            parser_classes=[JSONParser, FormParser, MultiPartParser])
    def add_utility_bill(self, request, pk=None):
        group = self.get_object()
        serializer = self._utility_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(group=group)
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response(serializer.data, status=201)

    @action(detail=True, methods=["put", "delete"], url_path=r"utility-bills/(?P<bill_id>[0-9]+)",
            parser_classes=[JSONParser, FormParser, MultiPartParser])
    def manage_utility_bill(self, request, pk=None, bill_id=None):
        from django.shortcuts import get_object_or_404
        from rest_framework.exceptions import NotFound
        bill = get_object_or_404(GroupedVillaUtilityBill, pk=bill_id, group=self.get_object())
        if not self._utility_visible(bill):
            raise NotFound()
        if request.method == "DELETE":
            bill.delete()
            return Response(status=204)
        serializer = self._utility_serializer(bill, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response(serializer.data)

    @action(detail=True, methods=["get"], url_path=r"utility-bills/(?P<bill_id>[0-9]+)/attachment")
    def utility_bill_attachment(self, request, pk=None, bill_id=None):
        from django.http import FileResponse
        from django.shortcuts import get_object_or_404
        from rest_framework.exceptions import NotFound
        bill = get_object_or_404(GroupedVillaUtilityBill, pk=bill_id, group=self.get_object())
        if not bill.invoice_pdf or not self._utility_visible(bill):
            raise NotFound()
        response = FileResponse(bill.invoice_pdf.open("rb"), as_attachment=True,
                                filename=f"utility-bill-{bill.pk}.pdf", content_type="application/pdf")
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["get"], url_path="communal-expenses")
    def communal_expenses(self, request, pk=None):
        """Read the actual allocated charges, including older members of this group."""
        return self._communal_expense_report(
            self.get_object(),
            request.query_params.get("month", timezone.localdate().strftime("%Y-%m")),
        )

    def _communal_expense_report(self, group, month, *, include_confidential=False):
        """Shared calculation for the normal report and management-only archive."""
        from calendar import monthrange
        from datetime import date
        from decimal import Decimal
        from .customer_statement_export import _vat_parts

        try:
            start = date.fromisoformat(month + "-01")
            end = min(start.replace(day=monthrange(start.year, start.month)[1]), timezone.localdate())
        except (ValueError, TypeError):
            raise APIValidationError({"month": "Enter a valid month (YYYY-MM)."})

        zero = Decimal("0.00")
        members = list(group.members.select_related("house").order_by("house_id"))
        villas = {
            member.house_id: {"id": member.house_id, "name": member.house.name,
                              "xiliosta": member.xiliosta, "programs": zero,
                              "work": zero, "extras": zero, "invoices": zero, "utilities": zero}
            for member in members
        }
        entries = WorkEntry.objects.filter(grouped_villa=group, shared_batch_id__isnull=False, grouped_as_normal=False)
        invoices = Invoice.objects.filter(grouped_villa=group, shared_batch_id__isnull=False, grouped_as_normal=False)
        # A villa can become confidential after a job is saved. Hide the entire
        # corresponding batch so the visible charges never disclose a partial split.
        blocked_work = (entries.none() if include_confidential else
                        entries.filter(house__customer__is_confidential=True)).values("shared_batch_id")
        blocked_invoices = (invoices.none() if include_confidential else
                            invoices.filter(house__customer__is_confidential=True)).values("shared_batch_id")
        restricted = (
                entries.filter(shared_batch_id__in=blocked_work, work_date__range=(start, end)).exists()
                or invoices.filter(shared_batch_id__in=blocked_invoices, invoice_date__range=(start, end)).exists()
        )
        entries = entries.exclude(shared_batch_id__in=blocked_work).filter(
            ownership="customer", house__customer__isnull=False,
            house__is_company_property=False, work_date__range=(start, end),
        ).select_related("house", "service")
        invoices = invoices.exclude(shared_batch_id__in=blocked_invoices).filter(
            ownership="customer", house__customer__isnull=False,
            house__is_company_property=False, invoice_date__range=(start, end),
        ).select_related("house", "supplier")

        batches = {}

        def add(kind, record, day, label, reference, work=zero, extras=zero, invoice=zero):
            key = (kind, str(record.shared_batch_id), day)
            item = batches.setdefault(key, {
                "id": f"{kind}-{record.shared_batch_id}-{day}", "date": day.isoformat(),
                "kind": kind, "labels": [], "references": [], "descriptions": [],
                "allocations": {},
            })
            for field, value in (("labels", label), ("references", reference),
                                 ("descriptions", record.description)):
                if value and value not in item[field]:
                    item[field].append(value)
            house = villas.setdefault(record.house_id, {
                "id": record.house_id, "name": record.house.name,
                "xiliosta": None, "programs": zero,
                "work": zero, "extras": zero, "invoices": zero, "utilities": zero,
            })
            house["work"] += work
            house["extras"] += extras
            house["invoices"] += invoice
            item["allocations"][record.house_id] = (
                    item["allocations"].get(record.house_id, zero) + work + extras + invoice
            )

        for entry in entries.order_by("work_date", "pk"):
            add("work", entry, entry.work_date, entry.service.name, "",
                work=entry.customer_charge, extras=entry.additional_charges)
        for invoice in invoices.order_by("invoice_date", "pk"):
            add("invoice", invoice, invoice.invoice_date, invoice.supplier.name,
                invoice.invoice_number, invoice=invoice.amount)

        utility_bills = []
        for bill in group.utility_bills.filter(invoice_date__range=(start, end)).order_by("invoice_date", "pk"):
            if not include_confidential and not self._utility_visible(bill):
                restricted = True
                continue
            utility_bills.append(bill)
            allocations = {}
            for share, amount in bill.allocated_amounts():
                house = villas.setdefault(share["house_id"], {
                    "id": share["house_id"], "name": share["name"], "xiliosta": None,
                    "programs": zero, "work": zero, "extras": zero, "invoices": zero, "utilities": zero,
                })
                house["utilities"] += amount
                allocations[share["house_id"]] = amount
            batches[("utility", bill.pk)] = {
                "id": f"utility-{bill.pk}", "date": bill.invoice_date.isoformat(), "kind": bill.bill_type,
                "labels": [bill.provider_name] if bill.provider_name else [],
                "references": [bill.invoice_number] if bill.invoice_number else [],
                "descriptions": [f"{bill.billing_from:%d/%m/%Y} – {bill.billing_to:%d/%m/%Y}"]
                                + ([bill.notes] if bill.notes else []),
                "allocations": allocations,
            }

        for house in villas.values():
            # Apply the same VAT convention as the existing customer statement.
            net, vat, gross = _vat_parts(house["work"])
            house["work_gross"] = gross
            house["work_vat"] = vat
            house["total"] = gross + house["extras"] + house["invoices"] + house["utilities"]

        items = []
        for item in batches.values():
            item["total"] = sum(item["allocations"].values(), zero)
            items.append(item)
        programs = list(group.programs.all())
        program_total = sum((p.price for p in programs if end >= start and
                             p.start_date <= end and (p.end_date is None or p.end_date >= start)), zero)
        program_gross = _vat_parts(program_total)[2]
        # Allocate the gross monthly plot fee for the report only. Never write
        # VillaProgram, WorkEntry, Invoice or customer balance records here.
        # Largest-remainder rounding preserves the exact plot total to the cent.
        from .customer_statement_export import program_shares
        shares = program_shares(members, program_gross)
        allocation_valid = bool(shares)
        for house_id, amount in shares.items():
            villas[house_id]["programs"] = amount
            villas[house_id]["total"] += amount
        unallocated = zero if allocation_valid else program_gross
        villa_total = sum((row["total"] for row in villas.values()), zero)
        return Response({
            "group": group.name, "month": start.strftime("%Y-%m"), "restricted": restricted,
            "programs": self._program_serializer(programs, many=True).data,
            "utility_bills": self._utility_serializer(utility_bills, many=True).data,
            "program_total": program_total,
            "program_gross": program_gross,
            "villa_total": villa_total,
            "program_allocation_valid": allocation_valid,
            "program_unallocated": unallocated,
            "items": sorted(items, key=lambda row: (row["date"], row["id"])),
            "villas": sorted(villas.values(), key=_communal_house_sort_key),
            "total": villa_total + unallocated,
        }, headers={"Cache-Control": "private, no-store"})

    def _validate_members(self, serializer):
        for member in serializer.validated_data.get("members", []):
            house = member["house"]
            if house.customer_id and house.customer.is_confidential:
                raise APIValidationError({"members": "Confidential villas cannot be added to a group."})

    def perform_create(self, serializer):
        self._validate_members(serializer)
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._validate_members(serializer)
        super().perform_update(serializer)


from .models import PoolMaintenance, PoolSchedule
from .pool_maintenance import generate_weekly_pool_maintenance


def pool_financial_dashboard(year, projection_start=None):
    """All customer pool contracts and pool department activity, without confidentiality filtering."""
    from datetime import date
    from decimal import Decimal
    from django.db.models import Sum
    from .services import get_month_dates, extra_check_total, money
    from .models import Ownership

    today = timezone.localdate()
    zero = Decimal('0.00')
    departments = [d for d in Department.objects.all() if 'pool' in d.name.casefold()]
    ids = [d.pk for d in departments]
    employees = Employee.objects.filter(department_id__in=ids)
    salaried = list(employees.filter(is_active=True, salary_type='monthly'))
    programs = list(VillaProgram.objects.filter(program_type='pool', house__is_company_property=False,
                                                house__customer__isnull=False).select_related('house'))
    plot_programs = list(GroupedVillaProgram.objects.filter(program_type="pool"))

    def total(qs, field):
        return money(qs.aggregate(v=Sum(field))['v'])

    def program_total(start, until):
        if until < start:
            return zero
        villa_fees = sum((p.price for p in programs if
                          (p.start_date or timezone.localdate(p.house.created_at)) <= until and (
                                      p.end_date is None or p.end_date >= start)), zero)
        plot_fees = sum(
            (p.price for p in plot_programs if p.start_date <= until and (p.end_date is None or p.end_date >= start)),
            zero)
        return money(villa_fees + plot_fees)

    def salary_total(until):
        return money(sum((e.monthly_salary for e in salaried if e.hire_date is None or e.hire_date <= until), zero))

    # Gifts are annual, manually recorded costs, not monthly contributions.
    # Spread the selected year's recorded gifts over its twelve months.
    annual_gifts = total(IkaGift.objects.filter(
        employee__in=employees, period__year=year, period__lte=today,
    ), 'amount')

    rows = []
    for month in range(1, 13):
        start, end = get_month_dates(year, month)
        cutoff = min(end, today)
        actual_program = program_total(start, cutoff)
        projected_program = program_total(start, end)
        work = salary = ika = fuel = gift_monthly = zero
        if cutoff >= start:
            work = total(WorkEntry.objects.filter(service__department_id__in=ids, ownership=Ownership.CUSTOMER,
                                                  house__is_company_property=False, house__customer__isnull=False,
                                                  work_date__range=(start, cutoff)), 'customer_charge')
            work += sum((extra_check_total(None, start, cutoff, department=d) for d in departments), zero)
            salary = salary_total(cutoff)
            # Allocate any rounding cents across the year so 12 shares
            # sum to the exact recorded annual gift total.
            gift_monthly = money(annual_gifts * month / 12) - money(annual_gifts * (month - 1) / 12)
            ika = total(IKA.objects.filter(employee__in=employees, period=start), 'amount') + gift_monthly
            fuel = total(Company_Gas.objects.filter(employee__in=employees, date__range=(start, cutoff)), 'price_total')
        projected_salary = salary_total(end)
        revenue = actual_program + work
        costs = salary + ika + fuel
        rows.append(dict(month=month, program=actual_program, work=work, revenue=revenue, salary=salary, ika=ika,
                         gift_monthly=gift_monthly, fuel=fuel, costs=costs, profit=revenue - costs,
                         projected_program=projected_program, projected_salary=projected_salary))
    keys = [k for k in rows[0] if k != 'month']
    totals = {k: sum((r[k] for r in rows), zero) for k in keys}
    totals['projected_revenue'] = totals['projected_program'] + totals['work']
    # Exactly twelve consecutive billing months, possibly across calendar years.
    # Keep the rolling forecast independent of the selected monthly report.
    forecast_start = projection_start or date(year, 1, 1)
    periods = []
    for offset in range(12):
        index = forecast_start.month - 1 + offset
        periods.append(get_month_dates(forecast_start.year + index // 12, index % 12 + 1))
    forecast_end = periods[-1][1]
    horizon = min(today, forecast_end)
    active = list(employees.filter(is_active=True))
    eligible = {e.pk: e for e in active if e.hire_date is None or e.hire_date <= forecast_end}

    def projected_ika():
        history = list(IKA.objects.filter(employee__in=employees, period__lte=horizon)
                       .order_by("employee_id", "period", "pk").values_list("employee_id", "period", "amount"))
        actual = {(employee_id, period): amount for employee_id, period, amount in history if
                  forecast_start <= period <= forecast_end}
        latest = {}
        for employee_id, period, amount in history:
            latest[employee_id] = amount
        total_amount = sum(actual.values(), zero)
        estimated_amount = zero
        missing_reference = set()
        for employee_id, employee in eligible.items():
            has_reference = employee_id in latest
            for start, end in periods:
                if (employee.hire_date is not None and employee.hire_date > end) or (employee_id, start) in actual:
                    continue
                amount = latest.get(employee_id)
                if amount is not None:
                    estimated_amount += amount
                elif not has_reference:
                    missing_reference.add(employee_id)
        return money(total_amount + estimated_amount), money(estimated_amount), len(missing_reference)

    expected_ika, estimated_ika, missing_ika = projected_ika()
    # Use one year's worth of actual gift records as the forecast reference.
    # Never carry forward a gift from each distinct month across multiple years.
    reference_index = horizon.year * 12 + horizon.month - 1 - 11
    reference_start = date(reference_index // 12, reference_index % 12 + 1, 1)
    gift_records = list(IkaGift.objects.filter(
        employee_id__in=eligible, period__range=(reference_start, horizon),
    ).values_list("employee_id", "period", "amount"))
    expected_gifts = money(sum((amount for _, _, amount in gift_records), zero))
    estimated_gifts = money(sum((amount for _, period, amount in gift_records
                                 if not forecast_start <= period <= forecast_end), zero))
    missing_gifts = len(set(eligible) - {employee_id for employee_id, _, _ in gift_records})
    projection = {
        "start_month": forecast_start.strftime("%Y-%m"),
        "end_month": forecast_end.strftime("%Y-%m"),
        "month_count": len(periods),
        "program_revenue": sum((program_total(start, end) for start, end in periods), zero),
        "salary": sum((salary_total(end) for start, end in periods), zero),
        "ika": expected_ika,
        "gifts": expected_gifts,
        "monthly_gifts": money(expected_gifts / 12),
        "estimated_ika": estimated_ika,
        "estimated_gifts": estimated_gifts,
        "missing_ika_employees": missing_ika,
        "missing_gift_employees": missing_gifts,
        "non_monthly_employees": sum(e.salary_type != "monthly" for e in eligible.values()),
    }
    return {'year': year, 'current_month': today.month, 'current_year': today.year, 'months': rows, 'totals': totals,
            'projection': projection, 'departments': [d.name for d in departments]}


class PoolMaintenanceView(APIView):
    permission_classes = [BusinessAccess]

    def _houses(self):
        return House.objects.filter(
            is_company_property=False, customer__isnull=False,
        )

    def get(self, request):
        today = timezone.localdate()
        if request.query_params.get("financials") == "1":
            try:
                year = int(request.query_params.get("year", today.year))
                if not 1900 <= year <= 9998:
                    raise ValueError()
            except (TypeError, ValueError):
                raise APIValidationError({"year": "Invalid year."})
            projection_start = None
            if "projection_start" in request.query_params:
                from datetime import date
                try:
                    value = request.query_params["projection_start"]
                    projection_start = date.fromisoformat(value + "-01")
                    if projection_start.strftime("%Y-%m") != value or not 1900 <= projection_start.year <= 9997:
                        raise ValueError()
                except (TypeError, ValueError):
                    raise APIValidationError({"projection_start": "Invalid starting month (YYYY-MM)."})
            return Response(pool_financial_dashboard(year, projection_start=projection_start),
                            headers={"Cache-Control": "private, no-store"})
        monday = today - timedelta(days=today.weekday())
        houses = self._houses()
        subscriptions = list(VillaProgram.objects.filter(
            program_type="pool", house__in=houses,
        ).order_by("house__name", "start_date", "pk").values(
            "id", "house_id", "house__name", "price", "start_date", "end_date", "house__created_at",
        ))
        subscriptions.extend({
                                 "id": f"plot-{p.pk}", "house_id": f"plot-{p.group_id}",
                                 "house__name": p.group.name, "price": p.price,
                                 "start_date": p.start_date, "end_date": p.end_date, "is_plot": True,
                             } for p in GroupedVillaProgram.objects.filter(program_type="pool").select_related("group"))
        # Order the subscriptions by their first visit in the weekly schedule.
        # A plot can have different member villas on different days; use its earliest
        # scheduled member. Merge seasonal contracts after ordering.
        from .models import GroupedVillaMember
        schedules = list(PoolSchedule.objects.filter(house__in=houses)
                         .select_related("house").order_by("weekday", "house__name", "pk"))
        first_visit = {}
        for index, item in enumerate(schedules):
            first_visit.setdefault(item.house_id, index)
        plot_visit = {}
        for group_id, house_id in GroupedVillaMember.objects.values_list("group_id", "house_id"):
            if house_id in first_visit:
                key = f"plot-{group_id}"
                plot_visit[key] = min(plot_visit.get(key, len(schedules)), first_visit[house_id])

        def subscription_order(row):
            rank = (plot_visit if row.get("is_plot") else first_visit).get(row["house_id"], len(schedules))
            return rank, row["house__name"].casefold(), str(row["start_date"] or ""), str(row["id"])

        subscriptions.sort(key=subscription_order)
        subscriptions = _merge_pool_subscriptions(subscriptions, today)
        if request.query_params.get("subscriptions_pdf") == "1":
            return _pool_subscriptions_pdf(subscriptions, request.query_params)
        visits = PoolMaintenance.objects.filter(
            house__in=houses, maintenance_date__range=(monday, today),
        ).select_related("house")
        return Response({
            "houses": list(houses.order_by("name", "pk").values(
                "id", "name", "area", "customer__name", "customer__company_name",
                "customer__is_confidential",
            )),
            "subscriptions": subscriptions,
            "week_start": monday.isoformat(),
            "through_date": today.isoformat(),
            "schedule": [
                {"house_id": item.house_id, "house_name": item.house.name,
                 "weekday": item.weekday}
                for item in schedules
            ],
            "visits": [
                {"id": item.pk, "house_id": item.house_id,
                 "house_name": item.house.name,
                 "maintenance_date": item.maintenance_date.isoformat()}
                for item in visits
            ],
        }, headers={"Cache-Control": "private, no-store"})

    @transaction.atomic
    def put(self, request):
        rows = request.data.get("schedule")
        if not isinstance(rows, list):
            raise APIValidationError({"schedule": "Expected a list of villa and weekday assignments."})
        houses = self._houses()
        allowed = set(houses.values_list("pk", flat=True))
        desired = set()
        for row in rows:
            if not isinstance(row, dict):
                raise APIValidationError({"schedule": "Invalid assignment."})
            house_id, weekday = row.get("house_id"), row.get("weekday")
            if type(house_id) is not int or house_id not in allowed:
                raise APIValidationError({"schedule": "Invalid or unavailable villa."})
            if type(weekday) is not int or weekday not in range(7):
                raise APIValidationError({"schedule": "Invalid weekday."})
            desired.add((house_id, weekday))
        # Only replace schedules visible to this business endpoint.
        list(House.objects.select_for_update().filter(pk__in=allowed).order_by("pk").values_list("pk", flat=True))
        existing = PoolSchedule.objects.filter(house_id__in=allowed)
        for item in existing:
            if (item.house_id, item.weekday) not in desired:
                item.delete()
        for house_id, weekday in sorted(desired):
            PoolSchedule.objects.get_or_create(house_id=house_id, weekday=weekday)
        return self.get(request)

    def post(self, request):
        if request.data.get("confirmed") is not True:
            raise APIValidationError({"confirmed": "Confirm that the scheduled maintenance was completed."})
        result = generate_weekly_pool_maintenance(
            house_ids=self._houses().values_list("pk", flat=True),
        )
        return Response(result)


def _communal_house_sort_key(row):
    """Natural plot/house order; Greek and Latin unit letters share ranks."""
    import re
    import unicodedata
    name = unicodedata.normalize("NFKC", str(row["name"])).strip().casefold()
    name = "".join(c for c in unicodedata.normalize("NFD", name)
                   if not unicodedata.combining(c))
    match = re.match(r"^(\d+)\s*[-.]?\s*([a-zα-ω]+)(?=$|[^a-zα-ω])", name)
    greek = {letter: i for i, letter in enumerate(
        ("α", "β", "γ", "δ", "ε", "στ", "ζ", "η", "θ", "ι", "κ", "λ", "μ", "ν", "ξ", "ο", "π", "ρ", "σ", "τ", "υ", "φ",
         "χ", "ψ", "ω"), 1)}
    if match:
        number, suffix = match.groups()
        rank = greek.get(suffix)
        if rank is None and len(suffix) == 1 and "a" <= suffix <= "z":
            rank = ord(suffix) - ord("a") + 1
        return (0, int(number), rank if rank is not None else 999, name, row["id"])
    return (1, 0, 0, name, row["id"])


# Monthly offline archive: management-only, independent of financial entries.
def communal_pool_dates(group, month):
    import re
    from datetime import timedelta
    from .models import PoolSchedule, PoolMaintenance, CompanyHoliday
    from .customer_statement_export import _period_bounds
    from .company_holidays import greek_holidays
    if re.sub(r"[^a-z0-9]", "", group.name.casefold()) != "seasandsoleil":
        return []
    start, end = _period_bounds(month)
    houses = group.members.values_list("house_id", flat=True)
    visits = set(PoolMaintenance.objects.filter(house_id__in=houses,
                                                maintenance_date__gte=start, maintenance_date__lt=end).values_list(
        "maintenance_date", flat=True))
    weekdays = set(PoolSchedule.objects.filter(house_id__in=houses).values_list("weekday", flat=True))
    periods = list(group.programs.filter(program_type="pool").values_list("start_date", "end_date"))
    holidays = greek_holidays(start.year)
    overrides = dict(CompanyHoliday.objects.filter(date__gte=start, date__lt=end).values_list("date", "is_day_off"))
    day = start
    while day < end:
        if (day.weekday() in weekdays and not overrides.get(day, day in holidays)
                and any(first <= day and (last is None or day <= last) for first, last in periods)):
            visits.add(day)
        day += timedelta(days=1)
    return sorted(visits)


def _archive_communal_pdf(group, month):
    from collections import defaultdict
    from datetime import date
    from decimal import Decimal
    from io import BytesIO
    from pathlib import Path
    from xml.sax.saxutils import escape

    from django.conf import settings
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, LongTable, TableStyle
    from .customer_statement_export import _font_names, _statement_logo_image

    report = GroupedVillaViewSet()._communal_expense_report(
        group, month, include_confidential=True
    ).data
    normal, bold = _font_names()
    zero = Decimal("0.00")
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4), leftMargin=34, rightMargin=34,
        topMargin=101, bottomMargin=36,
        title=f"Υπηρεσίες διαχείρισης κοινοχρήστων - {group.name}",
    )
    ink = colors.HexColor("#393638")
    muted = colors.HexColor("#746D71")
    rose = colors.HexColor("#B76B89")
    paper = colors.HexColor("#FAF8F9")
    light = colors.HexColor("#F8F2F4")
    line = colors.HexColor("#E5DCE0")
    style = ParagraphStyle("communal-cell", fontName=normal, fontSize=9,
                           leading=12, textColor=ink)
    head = ParagraphStyle("communal-header", parent=style, fontName=bold,
                          fontSize=8.7, textColor=colors.white)
    title = ParagraphStyle("communal-title", parent=style, fontSize=16, leading=21,
                           spaceAfter=12)
    section = ParagraphStyle("communal-section", parent=style, fontName=bold,
                             fontSize=12, leading=17, spaceBefore=10, spaceAfter=6,
                             keepWithNext=True)
    note = ParagraphStyle("communal-note", parent=style, fontSize=8, leading=11,
                          textColor=muted, spaceBefore=5)
    number = ParagraphStyle("communal-number", parent=style, alignment=TA_RIGHT)
    strong = ParagraphStyle("communal-strong", parent=style, fontName=bold)
    strong_number = ParagraphStyle("communal-strong-number", parent=number, fontName=bold)
    head_number = ParagraphStyle("communal-header-number", parent=head, alignment=TA_RIGHT)

    def p(value, st=style):
        return Paragraph(escape(str(value if value is not None else "")).replace("\n", "<br/>"), st)

    def decimal(value):
        return Decimal(str(value or 0))

    def money(value):
        return f"{decimal(value):,.2f}".translate(str.maketrans(",.", ".,"))

    def day(value):
        return date.fromisoformat(value).strftime("%d/%m/%Y")

    def xiliosta(value):
        if value is None:
            return "—"
        return f"{decimal(value):,.3f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,"))

    def table(headers, rows, widths, numeric):
        cells = [[p(h, head_number if i in numeric else head)
                  for i, h in enumerate(headers)]]
        for j, row in enumerate(rows):
            last = j == len(rows) - 1
            cells.append([
                p(v, strong_number if i in numeric and (last or i == len(row) - 1)
                else number if i in numeric else strong if last else style)
                for i, v in enumerate(row)
            ])
        width = doc.width - 12
        t = LongTable(cells, colWidths=[w / sum(widths) * width for w in widths],
                      repeatRows=1, splitInRow=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), ink),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, paper]),
            ("BACKGROUND", (0, -1), (-1, -1), light),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LINEBELOW", (0, 0), (-1, -1), .35, line),
            ("LINEABOVE", (0, -1), (-1, -1), .8, rose),
        ]))
        return t

    def suffix(index):
        result = ""
        while index:
            index, remainder = divmod(index - 1, 26)
            result = chr(97 + remainder) + result
        return result

    def invoice_reference(references):
        # Remove generated suffixes only when a complete split sequence matches.
        # Do not strip letters that are part of an original invoice number.
        refs = list(dict.fromkeys(str(r) for r in references if r))
        for ref in refs:
            if ref.endswith("a") and len(ref) > 1:
                base = ref[:-1]
                if set(refs) == {base + suffix(i) for i in range(1, len(refs) + 1)}:
                    return base
        return " ; ".join(refs) or "—"

    # The existing report applies VAT per house, not per work batch.
    # Distribute only that already-calculated difference to the corresponding
    # work rows, so the two tables reconcile without altering any charges.
    work_items = {i["id"]: i for i in report["items"] if i["kind"] == "work"}
    work_net = defaultdict(lambda: defaultdict(Decimal))
    if work_items:
        start = date.fromisoformat(month + "-01")
        next_month = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        for batch, work_date, house_id, charge in WorkEntry.objects.filter(
                grouped_villa=group, shared_batch_id__isnull=False,
                grouped_as_normal=False, ownership="customer",
                house__customer__isnull=False, house__is_company_property=False,
                work_date__gte=start, work_date__lt=next_month,
                work_date__lte=timezone.localdate(),
        ).values_list("shared_batch_id", "work_date", "house_id", "customer_charge"):
            key = f"work-{batch}-{work_date}"
            if key in work_items:
                work_net[house_id][key] += decimal(charge)

    work_adjustment = defaultdict(Decimal)
    standalone_adjustment = zero
    for v in report["villas"]:
        delta = decimal(v["work_gross"]) - decimal(v["work"])
        if not delta:
            continue
        weights = work_net[v["id"]]
        total = sum(weights.values(), zero)
        if total <= 0 or total != decimal(v["work"]) or any(w < 0 for w in weights.values()):
            standalone_adjustment += delta
            continue
        # Largest-remainder allocation of the existing VAT cents.
        cents = int(abs(delta) * 100)
        exact = [(key, Decimal(cents) * weight / total) for key, weight in weights.items()]
        parts = {key: int(value) for key, value in exact}
        order = sorted(exact, key=lambda pair: (-(pair[1] - parts[pair[0]]), pair[0]))
        for key, _ in order[:cents - sum(parts.values())]:
            parts[key] += 1
        for key, amount in parts.items():
            work_adjustment[key] += Decimal(amount) / 100 * (1 if delta >= 0 else -1)

    item_rows = [[date.fromisoformat(month + "-01").strftime("%m/%Y"),
                  "Αμοιβή", "Μηνιαία αμοιβή διαχείρισης (με ΦΠΑ)", "—",
                  money(report["program_gross"])]]
    categories = {"invoice": 1, "work": 2, "water": 3, "electricity": 3}
    for item in sorted(report["items"], key=lambda i: (categories.get(i["kind"], 4),
                                                       i["date"], i["id"])):
        kind = item["kind"]
        labels = [str(v) for v in item["labels"] if v]
        descriptions = [str(v) for v in item["descriptions"] if v]
        amount = decimal(item["total"])
        ref = " ; ".join(item["references"]) or "—"
        if kind == "invoice":
            label = "Τιμολόγιο"
            description = " · ".join(dict.fromkeys(descriptions))
            ref = invoice_reference(item["references"])
        elif kind == "work":
            label = "Εργασία"
            description = " · ".join(descriptions or labels)
            amount += work_adjustment[item["id"]]
        elif kind in ("water", "electricity"):
            label = "Λογαριασμός"
            labels = ["ΔΕΗ" if v.casefold() == "dei" else v for v in labels]
            description = " · ".join(labels + descriptions) or ("Νερό" if kind == "water" else "Ρεύμα")
        else:
            label = "Λοιπά"
            description = " · ".join(labels + descriptions)
        item_rows.append([day(item["date"]), label, description or "—", ref, money(amount)])
    for visit in communal_pool_dates(group, month):
        item_rows.append([visit.strftime("%d/%m/%Y"), "Επίσκεψη", "Συντήρηση πισίνας", "", ""])
    if standalone_adjustment:
        item_rows.append(["", "Εργασία", "Προσαρμογή ΦΠΑ εργασιών", "—",
                          money(standalone_adjustment)])
    item_rows.append(["Σύνολο", "", "", "", money(report["total"])])

    villa_rows = []
    fee = invoices = works = utilities = total = shares = zero
    for v in report["villas"]:
        work = decimal(v["work_gross"]) + decimal(v["extras"])
        villa_rows.append([v["name"], xiliosta(v["xiliosta"]), money(v["programs"]),
                           money(v["invoices"]), money(work), money(v["utilities"]),
                           money(v["total"])])
        shares += decimal(v["xiliosta"])
        fee += decimal(v["programs"])
        invoices += decimal(v["invoices"])
        works += work
        utilities += decimal(v["utilities"])
        total += decimal(v["total"])

    unallocated = decimal(report["program_unallocated"])
    if unallocated:
        villa_rows.append(["Μη κατανεμημένη αμοιβή", "—", money(unallocated),
                           money(0), money(0), money(0), money(unallocated)])
        fee += unallocated
        total += unallocated
    villa_rows.append(["Σύνολο", xiliosta(shares), money(fee), money(invoices),
                       money(works), money(utilities), money(total)])

    story = [
        p("Υπηρεσίες διαχείρισης κοινοχρήστων", title),
        p("Κοινόχρηστες εγγραφές", section),
        table(["Ημερομηνία", "Τύπος", "Περιγραφή", "Αρ. παραστατικού", "Ποσό (€)"],
              item_rows, [1.15, 1.3, 3.8, 1.55, 1.5], (4,)),
        p("Οι εργασίες εμφανίζονται με ΦΠΑ και τυχόν επιπλέον χρεώσεις. "
          "Τα ποσά συμφωνούν με την κατανομή ανά κατοικία.", note),
        p("Κατανομή ανά κατοικία", section),
        table(["Κατοικία", "Χιλιοστά", "Μηνιαία αμοιβή", "Τιμολόγια",
               "Εργασίες με ΦΠΑ", "Λογαριασμοί", "Σύνολο (€)"],
              villa_rows, [1.9, .85, 1.25, 1.1, 1.35, 1.15, 1.1], (1, 2, 3, 4, 5, 6)),
    ]
    if unallocated:
        story.append(p("Η μηνιαία αμοιβή δεν έχει κατανεμηθεί στις κατοικίες. "
                       "Ελέγξτε τα χιλιοστά της ομάδας.", note))

    months = ("ΙΑΝΟΥΑΡΙΟΣ", "ΦΕΒΡΟΥΑΡΙΟΣ", "ΜΑΡΤΙΟΣ", "ΑΠΡΙΛΙΟΣ", "ΜΑΪΟΣ",
              "ΙΟΥΝΙΟΣ", "ΙΟΥΛΙΟΣ", "ΑΥΓΟΥΣΤΟΣ", "ΣΕΠΤΕΜΒΡΙΟΣ", "ΟΚΤΩΒΡΙΟΣ",
              "ΝΟΕΜΒΡΙΟΣ", "ΔΕΚΕΜΒΡΙΟΣ")
    period = date.fromisoformat(month + "-01")
    month_label = f"{months[period.month - 1]} {period.year}"

    def brand(canvas, document):
        width, height = document.pagesize
        left = document.leftMargin + 6
        right = width - document.rightMargin - 6
        path = Path(getattr(settings, "CUSTOMER_STATEMENT_LOGO_PATH", None)
                    or Path(__file__).with_name("logo.webp"))
        canvas.saveState()
        try:
            image = _statement_logo_image(str(path), path.stat().st_mtime_ns)
            iw, ih = image.getSize()
            scale = min(170 / iw, 56 / ih)
            canvas.drawImage(image, left, height - 23 - ih * scale,
                             width=iw * scale, height=ih * scale, mask="auto")
        except (OSError, ValueError, ZeroDivisionError):
            canvas.setFont(bold, 15)
            canvas.setFillColor(ink)
            canvas.drawString(left, height - 45, "PAROS KATOIKIA")
        canvas.setFillColor(muted)
        canvas.setFont(bold, 10)
        canvas.drawRightString(right, height - 39, month_label)
        canvas.setFillColor(ink)
        canvas.setFont(normal, 11)
        canvas.drawRightString(right, height - 56, str(group.name))
        canvas.setStrokeColor(rose)
        canvas.line(left, height - 87, right, height - 87)
        canvas.setStrokeColor(line)
        canvas.line(left, 28, right, 28)
        canvas.setFillColor(muted)
        canvas.setFont(normal, 8)
        canvas.drawString(left, 15, "PAROS KATOIKIA  |  Κοινόχρηστα")
        canvas.drawRightString(right, 15, f"Σελίδα {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=brand, onLaterPages=brand)
    return buf.getvalue()


class MonthlyArchiveViewSet(viewsets.ViewSet):
    # Both are required: authenticated staff AND not a restricted technician.
    permission_classes = [IsAdminUser, BusinessAccess]

    @staticmethod
    def _error(exc):
        return APIValidationError({
            "detail": exc.messages[0],
            "code": getattr(exc, "code", None) or "archive_error",
        })

    def list(self, request):
        from .monthly_archive import archive_status, pending_archive_status
        try:
            result = (pending_archive_status(request.user.pk) if request.query_params.get('all') == '1'
                      else archive_status(request.query_params.get('month'), request.user.pk))
        except ModelValidationError as exc:
            raise self._error(exc)
        return Response(result, headers={"Cache-Control": "private, no-store"})

    @action(detail=False, methods=["get"], url_path="export")
    def export(self, request):
        from .monthly_archive import export_month, export_all_pending
        try:
            if request.query_params.get('all') == '1':
                return export_all_pending(request.user.pk, communal_pdf=_archive_communal_pdf)
            return export_month(request.query_params.get("month"), request.user.pk,
                                communal_pdf=_archive_communal_pdf)
        except ModelValidationError as exc:
            raise self._error(exc)

    @action(detail=False, methods=["post"], url_path="delete-files")
    def delete_files(self, request):
        from django.core.files.storage import default_storage
        from .monthly_archive import verified_deletion_paths, same_day_receipt
        from rest_framework.exceptions import APIException
        month = request.data.get("month")
        if request.data.get("confirmed") is not True:
            raise APIValidationError({"detail": "Confirm that the ZIP was saved and verified."})
        try:
            paths = verified_deletion_paths(month, request.user.pk)
            receipt = same_day_receipt(month, request.user.pk)
            if receipt is None:
                from .monthly_archive import SAME_DAY_MESSAGE
                raise ModelValidationError(SAME_DAY_MESSAGE, code="archive_same_day_required")
            # The protected-storage cleanup method is added in the next step.
            # Until then, this endpoint is deliberately unable to remove files.
            archive_files = getattr(default_storage, "archive_verified_files", None)
            if archive_files is None:
                raise APIException("Archive cleanup is not enabled yet.")
            removed = archive_files(paths, month=month, receipt=receipt, user_id=request.user.pk)
        except ModelValidationError as exc:
            raise self._error(exc)
        return Response({"deleted_files": removed}, headers={"Cache-Control": "private, no-store"})

