"""Customer-facing construction statement, separate from villa management.

No accounting records are created or changed. Fixed-price offers are shown
once as the agreed project price, never as a recurring monthly charge.
"""
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from django.conf import settings
from . import customer_statement_export
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, LongTable, TableStyle, Spacer,
)

from .models import WorkEntry, Invoice, CustomerPayment, Ownership, SpecialProject
from .customer_statement_export import (
    D, EURO, _font_names, _vat_parts, _money, _period_bounds,
    _statement_logo_image,
)


def construction_statement_data(project, month=None):
    """Project-to-date totals; optional month limits the detailed activity.

    The archive uses a month-end cutoff, including charges from earlier
    months in the project-to-date figures. No financial model is mutated.
    """
    as_of = timezone.localdate()
    start = None
    if month:
        start, end = _period_bounds(month)
        as_of = min(as_of, end - timedelta(days=1))

    works = list(WorkEntry.objects.filter(
        special_project=project, ownership=Ownership.CUSTOMER,
        house_id=project.house_id, work_date__lte=as_of
    ).select_related("service").order_by("work_date", "pk"))

    # Fixed-price purchase invoices are internal company costs, not
    # customer reimbursements. Do not expose them on a customer statement.
    fixed = project.billing_method == SpecialProject.BillingMethod.FIXED
    invoices = [] if fixed else list(Invoice.objects.filter(
        special_project=project, ownership=Ownership.CUSTOMER,
        house_id=project.house_id, invoice_date__lte=as_of
    ).select_related("supplier").order_by("invoice_date", "pk"))

    payments = list(CustomerPayment.objects.filter(
        customer_id=project.house.customer_id, invoice__special_project=project,
        invoice__ownership=Ownership.CUSTOMER, payment_date__lte=as_of,
    ).select_related("invoice").order_by("payment_date", "pk"))

    labour = sum((D(w.customer_charge) for w in works), Decimal("0"))
    extras = sum((D(w.additional_charges) for w in works), Decimal("0"))
    reimbursements = sum((D(i.amount) for i in invoices), Decimal("0"))
    paid = sum((D(p.amount) for p in payments), Decimal("0"))
    net, vat, gross = _vat_parts(D(project.offer_amount) if fixed else labour)
    total = gross if fixed else _money(gross + extras + reimbursements)
    inactive_offer = project.status in (
        SpecialProject.Status.DRAFT, SpecialProject.Status.SENT,
        SpecialProject.Status.REJECTED, SpecialProject.Status.CANCELLED,
    )

    def in_period(day):
        return start is None or day >= start

    return {
        "project": project, "fixed": fixed, "inactive_offer": inactive_offer,
        "as_of": as_of, "month": month,
        "works": [w for w in works if in_period(w.work_date)],
        "invoices": [i for i in invoices if in_period(i.invoice_date)],
        "payments": [p for p in payments if in_period(p.payment_date)],
        "net": net, "vat": vat, "gross": gross,
        "extras": Decimal("0") if fixed else extras,
        "reimbursements": reimbursements, "total": total,
        "linked_payments": paid, "less_recorded_payments": _money(total - paid),
    }


def build_construction_statement(project, month=None, language="en"):
    """Build PDF bytes suitable for the project page and monthly archive."""
    data = construction_statement_data(project, month)
    t = lambda en, el: el if language == "el" else en
    regular, bold = _font_names()
    navy = colors.HexColor("#203D36")
    green = colors.HexColor("#3D7561")
    light = colors.HexColor("#F3F6F3")
    muted = colors.HexColor("#61756C")

    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=38, rightMargin=38,
                            topMargin=97, bottomMargin=45,
                            title=f"Construction statement - {project.title}")
    body = ParagraphStyle("construction-body", fontName=regular, fontSize=9,
                          leading=13, textColor=navy)
    cell = ParagraphStyle("construction-cell", parent=body, fontSize=8, leading=11)
    header = ParagraphStyle("construction-header", parent=cell, fontName=bold,
                            textColor=colors.white)
    title = ParagraphStyle("construction-title", parent=body, fontName=bold,
                           fontSize=22, leading=27, textColor=navy, spaceAfter=12)
    section = ParagraphStyle("construction-section", parent=body, fontName=bold,
                             fontSize=13, leading=18, textColor=green,
                             spaceBefore=14, spaceAfter=7)
    note = ParagraphStyle("construction-note", parent=body, fontSize=8,
                          leading=12, textColor=muted)
    total_style = ParagraphStyle("construction-total", parent=body, fontName=bold,
                                 fontSize=13, leading=18, textColor=green)

    def p(value, style=body):
        return Paragraph(escape("" if value is None else str(value)).replace("\n", "<br/>"), style)

    def table(headers, rows, fractions, emphasis=False):
        items = [[p(h, header) for h in headers]]
        items += [[p(v, cell) for v in row] for row in rows]
        result = LongTable(items, colWidths=[doc.width * w for w in fractions],
                           repeatRows=1, splitInRow=1, hAlign="LEFT")
        rules = [
            ("BACKGROUND", (0, 0), (-1, 0), green),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LINEBELOW", (0, 0), (-1, -1), .3, colors.HexColor("#D7E3DC")),
        ]
        if emphasis:
            rules += [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#DDE6E1")),
                      ("LINEABOVE", (0, -1), (-1, -1), 1, green)]
        result.setStyle(TableStyle(rules))
        return result

    def day(value):
        return value.strftime("%d/%m/%Y")

    status_labels = {
        "draft": t("Draft", "Πρόχειρο"), "sent": t("Sent", "Απεστάλη"),
        "accepted": t("Accepted", "Εγκεκριμένο"),
        "in_progress": t("In progress", "Σε εξέλιξη"),
        "completed": t("Completed", "Ολοκληρωμένο"),
        "rejected": t("Rejected", "Απορρίφθηκε"),
        "cancelled": t("Cancelled", "Ακυρώθηκε"),
    }
    method = t("Fixed-price offer", "Συμφωνημένη τιμή") if data["fixed"] else t(
        "Actual hours and materials", "Πραγματικές ώρες και υλικά")
    summary = [
        p(t("Construction project statement", "Κατάσταση κατασκευαστικού έργου"), title),
        p(project.title, section),
        p(f"{t('Project', 'Έργο')}: {project.project_number}"),
        p(f"{t('Customer', 'Πελάτης')}: {project.house.customer.name}"),
        p(f"{t('Villa', 'Βίλα')}: {project.house.name}"),
        p(f"{t('Pricing', 'Τιμολόγηση')}: {method}"),
        p(f"{t('Status at export', 'Κατάσταση κατά την εξαγωγή')}: {status_labels.get(project.status, project.status)}"),
        p(f"{t('Financial figures through', 'Οικονομικά στοιχεία έως')}: {day(data['as_of'])}", note),
    ]
    if month:
        summary.append(p(f"{t('Detailed activity for month', 'Αναλυτικές εργασίες μήνα')}: {month} | " +
                         t("Financial totals are project-to-date, not a new monthly charge.",
                           "Τα οικονομικά σύνολα αφορούν το έργο έως σήμερα, όχι νέα μηνιαία χρέωση."), note))
    if project.description:
        summary += [Spacer(1, 6), p(project.description)]
    if not data["fixed"]:
        summary.append(p(f"{t('Current hourly rate', 'Τρέχον ωρομίσθιο')}: {EURO(project.hourly_charge)}", note))

    # Customer-facing total; no internal employee costs or margins.
    rows = [
        (t("Agreed price (net)" if data["fixed"] else "Labour (net)",
           "Συμφωνημένη τιμή (καθαρή)" if data["fixed"] else "Εργασίες (καθαρή αξία)"), EURO(data["net"])),
        (t("VAT", "ΦΠΑ"), EURO(data["vat"])),
    ]
    if not data["fixed"]:
        rows += [(t("Additional charges", "Επιπλέον χρεώσεις"), EURO(data["extras"])),
                 (t("Supplier invoice reimbursements", "Τιμολόγια προς αποζημίωση"), EURO(data["reimbursements"]))]
    rows.append((t("Total project price" if data["fixed"] else "Total project charges",
                   "Συνολική τιμή έργου" if data["fixed"] else "Σύνολο χρεώσεων έργου"), EURO(data["total"])))

    summary += [p(t("Project financial summary", "Οικονομικά στοιχεία έργου"), section),
                table([t("Description", "Περιγραφή"), t("Amount", "Ποσό")],
                      rows, [.73, .27], True)]
    if data["inactive_offer"]:
        summary.append(p(t("This project is not an accepted active bill. This document is not a request for payment.",
                           "Το έργο δεν αποτελεί εγκεκριμένη ενεργή χρέωση. Το έγγραφο δεν αποτελεί αίτημα πληρωμής."), note))
    if data["fixed"]:
        summary += [Spacer(1, 6), p(t("One-time agreed project price; labour and internal purchase costs are included. "
                                     "Payments for fixed-price projects are not separately tracked in this system. "
                                     "Confirm amounts already paid before requesting a remaining payment.",
                                     "Εφάπαξ συμφωνημένη τιμή. Οι εργασίες και τα εσωτερικά έξοδα περιλαμβάνονται. "
                                     "Οι πληρωμές έργων συμφωνημένης τιμής δεν καταχωρούνται χωριστά στο σύστημα. "
                                     "Ελέγξτε τις πληρωμές που έχουν γίνει πριν ζητήσετε υπόλοιπο."), note)]
    else:
        summary += [Spacer(1, 6),
                    p(f"{t('Recorded invoice-linked payments', 'Καταχωρημένες συνδεδεμένες πληρωμές')}: {EURO(data['linked_payments'])}"),
                    p(f"{t('Charges less recorded linked payments', 'Χρεώσεις μείον συνδεδεμένες πληρωμές')}: {EURO(data['less_recorded_payments'])}", total_style),
                    p(t("General customer payments and advances cannot be assigned to this project automatically. "
                        "Verify them before requesting payment.",
                        "Οι γενικές πληρωμές και προκαταβολές πελάτη δεν αντιστοιχίζονται αυτόματα στο έργο. "
                        "Ελέγξτε τις πριν ζητήσετε πληρωμή."), note)]

    summary.append(p(t("Construction work entries", "Κατασκευαστικές εργασίες"), section))
    work_rows = [
        [day(w.work_date), w.description or w.service.name,
         f"{D(w.hours):,.2f}", t("Included", "Περιλαμβάνεται") if data["fixed"] else EURO(w.customer_charge),
         "—" if data["fixed"] else EURO(w.additional_charges)]
        for w in data["works"]
    ]
    if work_rows:
        summary.append(table([t("Date", "Ημερομηνία"), t("Work performed", "Εργασία"),
                              t("Hours", "Ώρες"), t("Labour charge", "Χρέωση εργασίας"),
                              t("Extra charges", "Επιπλέον")],
                             work_rows, [.16, .40, .12, .17, .15]))
    else:
        summary.append(p(t("No recorded work for this period.", "Δεν υπάρχουν εργασίες για την περίοδο."), note))

    if not data["fixed"]:
        summary.append(p(t("Customer-charged supplier invoices", "Τιμολόγια που χρεώνονται στον πελάτη"), section))
        inv_rows = [[day(i.invoice_date), i.supplier.name, i.invoice_number,
                     i.description or "", EURO(i.amount)] for i in data["invoices"]]
        if inv_rows:
            summary.append(table([t("Date", "Ημερομηνία"), t("Supplier", "Προμηθευτής"),
                                  t("Invoice", "Τιμολόγιο"), t("Description", "Περιγραφή"),
                                  t("Amount", "Ποσό")], inv_rows, [.16, .24, .16, .27, .17]))
        else:
            summary.append(p(t("No customer-charged invoices for this period.", "Δεν υπάρχουν τιμολόγια για την περίοδο."), note))
        if data["payments"]:
            summary += [p(t("Invoice-linked payments", "Συνδεδεμένες πληρωμές"), section),
                        table([t("Date", "Ημερομηνία"), t("Invoice", "Τιμολόγιο"), t("Amount", "Ποσό")],
                              [[day(pay.payment_date), pay.invoice.invoice_number, EURO(pay.amount)] for pay in data["payments"]],
                              [.24, .50, .26])]

    def footer(canvas, document):
        canvas.saveState()
        top = document.pagesize[1]
        logo_path = Path(getattr(settings, "CUSTOMER_STATEMENT_LOGO_PATH", None)
                         or Path(customer_statement_export.__file__).with_name("logo.webp"))
        logo_drawn = False
        if logo_path.is_file():
            try:
                image = _statement_logo_image(str(logo_path), logo_path.stat().st_mtime_ns)
                iw, ih = image.getSize()
                scale = min(180 / iw, 61 / ih)
                width, height = iw * scale, ih * scale
                canvas.drawImage(image, document.leftMargin, top - 73 + (61 - height) / 2,
                                 width=width, height=height, mask="auto")
                logo_drawn = True
            except (OSError, ValueError, ZeroDivisionError):
                pass
        if not logo_drawn:
            canvas.setFont(bold, 15)
            canvas.setFillColor(navy)
            canvas.drawString(document.leftMargin, top - 38, "PAROS KATOIKIA")
        canvas.setFont(bold, 8)
        canvas.setFillColor(muted)
        canvas.drawRightString(document.pagesize[0] - document.rightMargin, top - 38,
                               t("CONSTRUCTION", "ΚΑΤΑΣΚΕΥΕΣ"))
        canvas.setStrokeColor(colors.HexColor("#B76B89"))
        canvas.line(document.leftMargin, top - 81, document.pagesize[0] - document.rightMargin, top - 81)
        canvas.setFont(regular, 8)
        canvas.setFillColor(muted)
        canvas.drawString(38, 23, f"PAROS KATOIKIA | {project.project_number}")
        canvas.drawRightString(A4[0]-38, 23, f"{t('Page', 'Σελίδα')} {document.page}")

        canvas.restoreState()

    doc.build(summary, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


def export_construction_statement(project, month=None, language="en"):
    pdf = build_construction_statement(project, month=month, language=language)
    suffix = f"_{month}" if month else ""
    return HttpResponse(pdf, content_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="Construction_{project.project_number}{suffix}.pdf"',
        "Cache-Control": "private, no-store",
    })
