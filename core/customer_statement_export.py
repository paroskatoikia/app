"""Customer statement ZIP: PDF report plus original invoice attachments.
Install alongside core/views.py and expose via CustomerViewSet action.
Requires reportlab (pip install reportlab).
"""
from collections import defaultdict
from functools import lru_cache
from xml.sax.saxutils import escape
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import unicodedata
from zipfile import ZipFile, ZIP_DEFLATED

from django.conf import settings
from django.http import HttpResponse
from django.db.models import Q
from django.core.exceptions import ValidationError
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import simpleSplit, ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle,
    KeepTogether, PageBreak, Flowable,
)
from reportlab.lib.pagesizes import A4
from .models import (
    House, WorkEntry, Invoice, VillaProgram, CustomerPayment,
    HouseInspection, HouseWaterReading, HouseWaterTankReading, ExtraCheck, PoolMaintenance, PoolSchedule,
)

from .material_billing import material_groups, material_total
from .services import extra_check_total
from .pool_maintenance import generate_pool_maintenance_for_period
from .company_holidays import is_company_day_off

D = lambda value: Decimal(str(value or '0'))
EURO = lambda value: f"{D(value):,.2f} EUR"
NAVY = colors.HexColor('#393638')
GREEN = colors.HexColor('#787275')
GOLD = colors.HexColor('#B76B89')
LIGHT = colors.HexColor('#F5F4F4')
MUTED = colors.HexColor('#696467')
HAIRLINE = colors.HexColor('#DEDADB')
INK = colors.HexColor('#393638')
PAPER = colors.HexColor('#F8F7F7')
WARM = colors.HexColor('#F8F0F3')


STATEMENT_EL = {
    "CUSTOMER STATEMENT": "ΚΑΤΑΣΤΑΣΗ ΛΟΓΑΡΙΑΣΜΟΥ",
    "BILLING PERIOD": "ΠΕΡΙΟΔΟΣ ΧΡΕΩΣΗΣ",
    "VILLA MANAGEMENT": "ΔΙΑΧΕΙΡΙΣΗ ΚΑΤΟΙΚΙΩΝ",
    "Customer statement": "Κατάσταση λογαριασμού",
    "Page": "Σελίδα",
    "Account statement": "Κατάσταση λογαριασμού",
    "Services & charges": "Υπηρεσίες και χρεώσεις",
    "COMMUNAL EXPENSES": "ΚΟΙΝΟΧΡΗΣΤΑ",
    "VILLA BREAKDOWN": "Ανάλυση ανά βίλα",
    "Period / Date": "Ημερομηνία",
    "Date": "Ημερομηνία",
    "Villa": "Βίλα",
    "Service / Monthly Fee": "Περιγραφή υπηρεσίας",
    "Service": "Υπηρεσία",
    "Units": "Ώρες / μονάδες",
    "Notes": "Σημειώσεις",
    "Charge": "Χρέωση",
    "Amount": "Ποσό",
    "Monthly": "Μηνιαία",
    "Recurring monthly fee": "Μηνιαία συνδρομή",
    "House check": "Έλεγχος κατοικίας",
    "Measurement": "Μέτρηση",
    "Water tank measurement": "Μέτρηση δεξαμενής",
    "Pool maintenance": "Συντήρηση πισίνας",
    "House cleaning": "Καθαρισμός κατοικίας",
    "Cleaning": "Καθαρισμός",
    "Gardening": "Κηπουρική",
    "Repairs": "Επισκευές",
    "Maintenance": "Συντήρηση",
    "Additional charges": "Επιπλέον χρεώσεις",
    "Materials / purchases": "Υλικά / αγορές",
    "Materials": "Υλικά",
    "Pool chemicals": "Χημικά πισίνας",
    "Paper products": "Χαρτικά",
    "Cleaning products": "Καθαριστικά",
    "Disinfectants": "Απολυμαντικά",
    "Laundry products": "Προϊόντα πλυντηρίου",
    "Personal hygiene": "Είδη προσωπικής υγιεινής",
    "Garbage bags": "Σακούλες απορριμμάτων",
    "Cleaning accessories": "Εξαρτήματα καθαρισμού",
    "Cleaning equipment": "Εξοπλισμός καθαρισμού",
    "Pool equipment": "Εξοπλισμός πισίνας",
    "Garden supplies": "Είδη κήπου",
    "Maintenance materials": "Υλικά συντήρησης",
    "Other materials": "Λοιπά υλικά",
    "Included": "Περιλαμβάνεται",
    "Flat fee": "Συμφωνημένη τιμή",
    "SUBTOTAL": "ΜΕΡΙΚΟ ΣΥΝΟΛΟ",
    "SUPPLIER INVOICES": "ΤΙΜΟΛΟΓΙΑ ΠΡΟΜΗΘΕΥΤΩΝ",
    "PREVIOUS AMOUNT": "ΠΡΟΗΓΟΥΜΕΝΟ ΥΠΟΛΟΙΠΟ",
    "PAYMENTS THIS MONTH (-)": "ΠΛΗΡΩΜΕΣ ΜΗΝΑ (-)",
    "AMOUNT DUE": "ΠΛΗΡΩΤΕΟ ΠΟΣΟ",
    "CREDIT BALANCE": "ΠΙΣΤΩΤΙΚΟ ΥΠΟΛΟΙΠΟ",
    "SUPPLIER INVOICES DETAIL": "Ανάλυση τιμολογίων προμηθευτών",
    "Invoice number": "Αριθμός τιμολογίου",
    "No records": "Δεν υπάρχουν εγγραφές",
    "No charges recorded for this period.": "Δεν υπάρχουν χρεώσεις για την περίοδο.",
    "Good": "Καλή κατάσταση",
    "Needs attention": "Χρειάζεται προσοχή",
    "Urgent": "Επείγον",
}
PROGRAM_LABELS = {
    "bp": ("Basic property management", "Βασικό πακέτο διαχείρισης"),
    "gardening": ("Garden maintenance", "Συντήρηση κήπου"),
    "pool": ("Pool maintenance", "Συντήρηση πισίνας"),
    "photovoltaic": ("Photovoltaic park management", "Διαχείριση φωτοβολταϊκού πάρκου"),
    "desalination": ("Desalination services", "Υπηρεσίες αφαλάτωσης"),
}
# Known standard services can be displayed in either language, without
# translating or changing user-entered work descriptions or customer names.
_EL_FOLDED = {k.casefold(): v for k, v in STATEMENT_EL.items()}
_EN_FOLDED = {v.casefold(): k for k, v in STATEMENT_EL.items()}
_EN_FOLDED.update({
    "υπηρεσίες οικιακής βοηθού": "House cleaning",
    "έλεγχος κατοικίας": "House check",
    "συντήρηση πισίνας": "Pool maintenance",
    "μέτρηση": "Measurement",
})


def _statement_language(customer, language=None):
    # Choose automatically from the customer name, independently of the app language.
    # Mixed Greek/Latin names use Greek, as any Greek letter indicates Greek text.
    name = unicodedata.normalize("NFC", str(customer.name or ""))
    value = language or ("el" if any(
        char.isalpha() and "GREEK" in unicodedata.name(char, "") for char in name
    ) else "en")
    if value not in ("en", "el"):
        raise ValidationError("Statement language must be en or el.")
    return value


def _statement_text(value, language):
    value = str(value)
    if language == "el":
        if value.startswith("VAT "):
            return "ΦΠΑ " + value[4:]
        if value.endswith(" hours"):
            return value[:-6].replace(".", ",") + " ώρες"
        if value.startswith("Extra Check - "):
            return "Επιπλέον έλεγχος - " + value[len("Extra Check - "):]
        if value.endswith(" (Flat fee)"):
            return _statement_text(value[:-11], language) + " (Συμφωνημένη τιμή)"
        return _EL_FOLDED.get(value.strip().casefold(), value)
    return _EN_FOLDED.get(value.strip().casefold(), value)


def _statement_program_label(program, language):
    labels = PROGRAM_LABELS.get(program.program_type)
    return labels[language == "el"] if labels else _statement_text(program.get_program_type_display(), language)


def _statement_amount(value, language):
    # Format for display only. Do not change the stored amount or tax calculation.
    match = re.fullmatch(r"(-?[0-9,]+\.[0-9]{2}) EUR", str(value))
    if not match:
        return str(value)
    amount = match.group(1)
    if language == "el":
        return amount.translate(str.maketrans(",.", ".,")) + " €"
    return amount + " €"


@lru_cache(maxsize=4)
def _statement_logo_image(filename, modified_ns):
    """Reuse a print-resolution compressed logo, not a full-resolution image per PDF."""
    from PIL import Image
    with Image.open(filename) as original:
        original.thumbnail((720, 244), Image.Resampling.LANCZOS)
        rgba = original.convert("RGBA")
        paper = Image.new("RGB", rgba.size, "white")
        paper.paste(rgba, mask=rgba.getchannel("A"))
        output = BytesIO()
        paper.save(output, format="JPEG", quality=90, optimize=True)
        output.seek(0)
    return ImageReader(output)


def _statement_brand_header(canvas, document, regular, bold, caption, language='en'):
    """Shared print-friendly branding. Logo is a local, committed asset."""
    left = document.leftMargin
    right = A4[0] - document.rightMargin
    top = A4[1]
    canvas.saveState()
    canvas.setFillColor(NAVY)
    canvas.rect(0, top - 4, A4[0], 4, fill=1, stroke=0)
    # Optional file setting; default works without editing settings.py.
    logo_path = Path(getattr(settings, 'CUSTOMER_STATEMENT_LOGO_PATH', None)
                     or Path(__file__).with_name('logo.webp'))
    logo_drawn = False
    if logo_path.is_file():
        try:
            image = _statement_logo_image(str(logo_path), logo_path.stat().st_mtime_ns)
            iw, ih = image.getSize()
            scale = min(180 / iw, 61 / ih)
            width, height = iw * scale, ih * scale
            canvas.drawImage(image, left, top - 73 + (61 - height) / 2,
                             width=width, height=height, mask='auto')
            logo_drawn = True
        except (OSError, ValueError, ZeroDivisionError):
            pass
    if not logo_drawn:
        canvas.setFillColor(NAVY)
        canvas.setFont(bold, 15)
        canvas.drawString(left, top - 38, 'PAROS KATOIKIA')
        canvas.setFont(regular, 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(left, top - 51, _statement_text('VILLA MANAGEMENT', language))
    canvas.setFillColor(MUTED)
    canvas.setFont(bold, 8)
    canvas.drawRightString(right, top - 35, _statement_text('CUSTOMER STATEMENT', language))
    canvas.setFont(regular, 8)
    canvas.drawRightString(right, top - 49, caption)
    canvas.setStrokeColor(GOLD)
    canvas.setLineWidth(0.8)
    canvas.line(left, top - 81, right, top - 81)
    canvas.setStrokeColor(HAIRLINE)
    canvas.setLineWidth(0.6)
    canvas.line(left, 42, right, 42)
    canvas.setFillColor(MUTED)
    canvas.setFont(regular, 8)
    canvas.drawString(left, 27, 'PAROS KATOIKIA  |  ' + _statement_text('Customer statement', language))
    canvas.drawRightString(right, 27, f'{_statement_text("Page", language)} {document.page}')
    canvas.restoreState()


def _statement_col_widths(widths, available):
    return [available * width / sum(widths) for width in widths]


# Default Greek standard VAT. Override in Django settings for special cases.
VAT_RATE = D(getattr(settings, 'CUSTOMER_STATEMENT_VAT_RATE', '0.24'))
PRICES_INCLUDE_VAT = getattr(settings, 'CUSTOMER_STATEMENT_PRICES_INCLUDE_VAT', False)


def _display_date(value):
    """Format report dates without changing chronological keys or source data."""
    if isinstance(value, datetime):
        return value.strftime('%d/%m/%Y %H:%M')
    if isinstance(value, date):
        return value.strftime('%d/%m/%Y')
    if isinstance(value, str):
        try:
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                return date.fromisoformat(value).strftime('%d/%m/%Y')
            if re.fullmatch(r'\d{4}-\d{2}', value):
                return datetime.strptime(value, '%Y-%m').strftime('%m/%Y')
        except ValueError:
            pass
    return value

def _money(value):
    return D(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def _vat_parts(value, customer=None):
    """Return (net, VAT, gross) based on the configured source-price convention."""
    value = _money(value)
    if PRICES_INCLUDE_VAT:
        net = _money(value / (Decimal('1') + VAT_RATE))
        vat = value - net
    else:
        net = value
        vat = _money(value * VAT_RATE)
    # Customer-facing pricing concession only. Original tax invoices and
    # accounting records must retain their actual tax amounts.
    if customer is not None and customer.is_confidential:
        return net, Decimal('0.00'), net
    return net, vat, net + vat



def _work_rows(w):
    """Keep each purchase row attached to its parent work entry."""
    label = w.service.name
    if w.special_project_id:
        label = "Construction Work - " + w.special_project.title
    if w.extra_check_id:
        return [(w.work_date.isoformat(), w.house.name, "Additional charges", "", w.additional_charges_notes or "Materials / purchases", EURO(w.additional_charges))]
    rows = [(w.work_date.isoformat(), w.house.name, label,
             ('Included' if w.special_project_id and w.special_project.billing_method == 'fixed' else f'{D(w.hours):,.2f} hours'.replace('.00 hours', ' hours')), w.description or '—', EURO(w.customer_charge))]
    if D(w.additional_charges) != 0:
        rows.append(('', '', 'Additional charges', '',
                     w.additional_charges_notes or 'Materials / purchases',
                     EURO(w.additional_charges)))
    return rows


def _activity_groups(works, activities):
    """Group daily service hours and charges; retain purchases and villa checks."""
    groups = []
    daily_work = defaultdict(list)
    for w in works:
        if w.extra_check_id:
            if D(w.additional_charges) != 0:
                groups.append(_work_rows(w))
            continue
        daily_work[(w.work_date, w.house_id, w.service_id, w.special_project_id, w.is_special)].append(w)
    for entries in daily_work.values():
        row = _work_rows(entries[0])[0]
        hours = sum((D(w.hours) for w in entries), D(0))
        charge = sum((D(w.customer_charge) for w in entries), D(0))
        descriptions = list(dict.fromkeys(w.description.strip() for w in entries if w.description and w.description.strip()))
        units = 'Included' if row[3] == 'Included' else f'{hours:,.2f} hours'.replace('.00 hours', ' hours')
        label = row[2] + (' (Flat fee)' if entries[0].is_special else '')
        group = [(row[0], row[1], label, units, '\n'.join(descriptions) or '—', EURO(charge))]
        for w in entries:
            group.extend(_work_rows(w)[1:])
        groups.append(group)
    groups.sort(key=lambda g: (g[0][0], g[0][1], g[0][2]))
    work_groups = {}
    for group in groups:
        work_groups[(group[0][0], group[0][1])] = group
    groups.extend([row] for row in activities if not (row[3] == '' and row[4] == 'Materials'))
    for row in activities:
        if not (row[3] == '' and row[4] == 'Materials'):
            continue
        parent = work_groups.get((row[0], row[1]))
        if parent is None:
            groups.append([row])
        else:
            parent.append(('', '', row[2], '', '', row[5]))
    return sorted(groups, key=lambda g: (g[0][0], g[0][1], g[0][2]))


def _statement_activity_rows(works, activities):
    """Minimal display rows, shared by the monthly PDF and Excel exports."""
    included_checks = {'House check', 'Measurement', 'Water tank measurement', 'Pool maintenance'}
    last_date = None
    for group in _activity_groups(works, activities):
        for row in group:
            day, villa, service, units, details, charge = row
            if day:
                display_day = '' if day == last_date else day
                last_date = day
            else:
                display_day = ''
            # Included recurring checks should look like the old manual statements.
            if service in included_checks and units == 'Included' and charge == EURO(0):
                units, charge = '', ''
            yield (display_day, villa, service, units, details, charge)


def _safe(value):
    s = unicodedata.normalize('NFKC', str(value or 'UNKNOWN'))
    s = re.sub(r'[^\w.\-]+', '_', s, flags=re.UNICODE).strip('._')
    return s[:100] or 'UNKNOWN'


def _font_names():
    # Set CUSTOMER_STATEMENT_FONT_PATH in settings for guaranteed Greek support.
    from pathlib import Path
    candidates = [getattr(settings, 'CUSTOMER_STATEMENT_FONT_PATH', None),
                  '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
                  'C:/Windows/Fonts/arial.ttf']
    bold_candidates = [getattr(settings, 'CUSTOMER_STATEMENT_BOLD_FONT_PATH', None),
                       '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
                       'C:/Windows/Fonts/arialbd.ttf']
    regular = next((str(p) for p in candidates if p and Path(p).is_file()), None)
    bold = next((str(p) for p in bold_candidates if p and Path(p).is_file()), None)
    if not regular:
        raise RuntimeError('Set CUSTOMER_STATEMENT_FONT_PATH to a Unicode TTF font (e.g. DejaVuSans.ttf).')
    if 'StatementRegular' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('StatementRegular', regular))
    if 'StatementBold' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('StatementBold', bold or regular))
    pdfmetrics.registerFontFamily('StatementRegular', normal='StatementRegular', bold='StatementBold')
    return 'StatementRegular', 'StatementBold'


class HorizontalBars(Flowable):
    def __init__(self, items, width=475, language="en"):
        super().__init__()
        self.language = language
        self.items = [(str(n), float(v)) for n, v in items if D(v) > 0]
        self.width = width
        self.height = max(34, len(self.items) * 39 + 8)

    def draw(self):
        c = self.canv
        if not self.items:
            c.setFont('StatementRegular', 9)
            c.drawString(5, 12, _statement_text('No charges recorded for this period.', self.language))
            return
        largest = max(v for _, v in self.items)
        for i, (name, value) in enumerate(self.items):
            y = self.height - (i + 1) * 39 + 12
            c.setFillColor(NAVY)
            c.setFont('StatementRegular', 9)
            c.drawString(4, y + 14, name[:56])
            c.setFillColor(LIGHT)
            c.roundRect(4, y, self.width - 115, 10, 4, fill=1, stroke=0)
            c.setFillColor(GREEN if i % 2 == 0 else GOLD)
            c.roundRect(4, y, max(2, (self.width - 115) * value / largest), 10, 4, fill=1, stroke=0)
            c.setFillColor(NAVY)
            c.setFont('StatementRegular', 8)
            c.drawRightString(self.width - 3, y + 1, _statement_amount(EURO(value), self.language))


def _month_count(program, today):
    if not program.start_date or program.start_date > today:
        return 0
    end = min(program.end_date or today, today)
    if end < program.start_date:
        return 0
    return (end.year - program.start_date.year) * 12 + end.month - program.start_date.month + 1


def _extra_check_rows(villa_ids, start, cutoff):
    return [(c.check_date.isoformat(), c.house.name, "Extra Check - " + c.title, "Flat fee", ("Details: " + c.description) if c.description else "—", EURO(c.flat_fee))
            for c in ExtraCheck.objects.filter(house_id__in=villa_ids, check_date__range=(start, cutoff)).select_related("house").order_by("check_date", "pk")]

def _extra_row_total(rows):
    return sum((D(r[-1].replace(" EUR", "").replace(",", "")) for r in rows if r[2].startswith("Extra Check - ") and r[3] == "Flat fee"), D(0))

def _customer_check_activity(villa_ids, start, cutoff, pool_through_date=None, pool_prepared=False):
    """Report-only activity rows; never create WorkEntry or add billable charges.

    Returns (date, villa name, service label, units, details, charge).
    All source records are scoped to the customer's villas and reporting dates.
    """
    if not villa_ids or cutoff < start:
        return []

    # Compare local dates, matching WorkEntry.work_date's monthly reporting window.
    activities = []
    inspections = (HouseInspection.objects.filter(
        house_id__in=villa_ids,
        inspection_date__date__gte=start,
        inspection_date__date__lte=cutoff,
    ).select_related('house').order_by('inspection_date', 'pk'))
    for item in inspections:
        # Do not repeat staff names or routine "Good" conditions. Keep issues and notes.
        details = item.notes.strip()
        if item.condition != 'good':
            details = '; '.join(filter(None, [item.get_condition_display(), details]))
        activities.append((
            timezone.localtime(item.inspection_date).date().isoformat(),
            item.house.name, 'House check', 'Included', details, EURO(0),
        ))

    meters = (HouseWaterReading.objects.filter(
        house_id__in=villa_ids,
        reading_date__date__gte=start,
        reading_date__date__lte=cutoff,
    ).select_related('house__info').order_by('reading_date', 'pk'))
    for item in meters:
        info = getattr(item.house, 'info', None)
        meter = str(getattr(info, 'water_meter_number', '') or '').strip()
        reading = format(item.meter_litres, 'f')
        if '.' in reading:
            reading = reading.rstrip('0').rstrip('.')
        details = f"DEYAP{(' ' + meter) if meter else ''}: {reading} L"
        if item.notes.strip():
            details += f"; {item.notes.strip()}"
        activities.append((
            timezone.localtime(item.reading_date).date().isoformat(),
            item.house.name, 'Measurement', 'Included', details, EURO(0),
        ))

    tank_checks = (HouseWaterTankReading.objects.filter(
        tank__house_id__in=villa_ids,
        reading_date__date__gte=start,
        reading_date__date__lte=cutoff,
    ).select_related('tank', 'tank__house').order_by('reading_date', 'pk'))
    for item in tank_checks:
        details = f"{item.tank.name}: {item.get_visual_level_display()}"
        if item.notes.strip():
            details += f"; {item.notes.strip()}"
        activities.append((
            timezone.localtime(item.reading_date).date().isoformat(),
            item.tank.house.name, 'Water tank measurement', 'Included', details, EURO(0),
        ))

    if not pool_prepared:
        generate_pool_maintenance_for_period(
            house_ids=villa_ids, start=start, through_date=cutoff,
        )
    pool_visits = (PoolMaintenance.objects.filter(
        house_id__in=villa_ids,
        maintenance_date__range=(start, cutoff),
    ).select_related('house').order_by('maintenance_date', 'pk'))
    for item in pool_visits:
        activities.append((
            item.maintenance_date.isoformat(),
            item.house.name, 'Pool maintenance', 'Included',
            '', EURO(0),
        ))

    # Upcoming pool visits are shown from the permanent schedule only.
    # Do not register future maintenance records or create billable work.
    pool_through_date = pool_through_date or cutoff
    day = cutoff + timedelta(days=1)
    if day <= pool_through_date:
        from .company_holidays import greek_holidays
        from .models import CompanyHoliday
        overrides = dict(CompanyHoliday.objects.filter(
            date__range=(day, pool_through_date)
        ).values_list("date", "is_day_off"))
        active_periods = defaultdict(list)
        for house_id, begins, ends in VillaProgram.objects.filter(
            house_id__in=villa_ids, program_type="pool"
        ).filter(Q(start_date__isnull=True) | Q(start_date__lte=pool_through_date)).filter(
            Q(end_date__isnull=True) | Q(end_date__gte=day)
        ).values_list("house_id", "start_date", "end_date"):
            active_periods[house_id].append((begins, ends))
        schedules = defaultdict(list)
        for weekday, house_id, name in PoolSchedule.objects.filter(
            house_id__in=active_periods, house__is_company_property=False,
            house__customer__isnull=False,
        ).values_list("weekday", "house_id", "house__name"):
            schedules[weekday].append((house_id, name))
        while day <= pool_through_date:
            if not overrides.get(day, day in greek_holidays(day.year)):
                for house_id, name in schedules[day.weekday()]:
                    if any((begins is None or begins <= day) and (ends is None or ends >= day)
                           for begins, ends in active_periods[house_id]):
                        activities.append((
                            day.isoformat(), name, "Pool maintenance", "Included", "", EURO(0),
                        ))
            day += timedelta(days=1)

    return sorted(activities, key=lambda row: (row[0], row[1], row[2]))


def _build_pdf(customer, villas, works, invoices, programs, payments, today):
    regular, bold = _font_names()
    buffer = BytesIO()
    doc = BaseDocTemplate(buffer, pagesize=A4, leftMargin=42, rightMargin=42,
                          topMargin=97, bottomMargin=56, title=f'Customer statement - {customer.name}')
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, leftPadding=0,
                  rightPadding=0, topPadding=0, bottomPadding=0)

    def page(canvas, document):
        _statement_brand_header(canvas, document, regular, bold, 'CUSTOMER ACCOUNT')

    doc.addPageTemplates(PageTemplate(id='statement', frames=frame, onPage=page))
    title = ParagraphStyle('title', fontName=bold, fontSize=24, leading=29, textColor=NAVY, spaceAfter=12)
    h2 = ParagraphStyle('h2', fontName=bold, fontSize=12, leading=16, textColor=NAVY, spaceBefore=15, spaceAfter=8)
    body = ParagraphStyle('body', fontName=regular, fontSize=9, leading=15, textColor=NAVY, spaceAfter=9)
    small = ParagraphStyle('small', fontName=regular, fontSize=8, leading=11, textColor=NAVY)
    muted = ParagraphStyle('muted', fontName=regular, fontSize=8, leading=12, textColor=MUTED, spaceAfter=9)
    story = [Paragraph('YOUR PROPERTY, IN PERSPECTIVE', muted),
             Paragraph('Customer statement', title),
             Paragraph(escape(customer.name), ParagraphStyle('customer', parent=h2, fontSize=16, spaceBefore=0)),
             Paragraph(f'Prepared {today:%d/%m/%Y}  |  All amounts in EUR  |  Through {today:%d/%m/%Y}', muted)]

    work_total = sum((D(w.customer_charge) for w in works), Decimal('0'))
    material_items = material_groups([v.pk for v in villas], cutoff=today)
    additional_total = sum((D(w.additional_charges) for w in works), Decimal('0')) + sum((value for _, value in material_items), D(0))
    invoice_total = sum((D(i.amount) for i in invoices), Decimal('0'))
    program_total = sum((D(p.price) * _month_count(p, today) for p in programs), Decimal('0'))
    invoice_ids = {i.pk for i in invoices}
    paid = sum((D(p.amount) for p in payments), Decimal('0'))
    charges = work_total + additional_total + invoice_total + program_total
    balance = charges - paid
    counts = len(works)
    story.append(Paragraph('AT A GLANCE', h2))
    cards = [[Paragraph('TOTAL CHARGES', muted), Paragraph('PAYMENTS RECEIVED', muted), Paragraph('OUTSTANDING / CREDIT', muted)],
             [Paragraph(EURO(charges), body), Paragraph(EURO(paid), body), Paragraph(EURO(abs(balance)), body)]]
    t = Table(cards, colWidths=[doc.width / 3] * 3)
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), LIGHT), ('BOX', (0, 0), (-1, -1), 0.4, colors.HexColor('#DDE8E0')),
                           ('TOPPADDING', (0, 0), (-1, -1), 12), ('BOTTOMPADDING', (0, 0), (-1, -1), 8)]))
    story.extend([t, Spacer(1, 10)])
    story.append(Paragraph(
        f'This statement covers <b>{len(villas)} villa(s)</b> and <b>{counts} recorded work entries</b>. '
        f'Work services contributed <b>{EURO(work_total)}</b>; additional charges <b>{EURO(additional_total)}</b>; villa-linked supplier invoices '
        f'contributed <b>{EURO(invoice_total)}</b>; and dated monthly villa programs '
        f'contributed <b>{EURO(program_total)}</b>. Allocated payments total <b>{EURO(paid)}</b>. '
        + (f'The remaining balance is <b>{EURO(balance)}</b>.' if balance >= 0 else f'The account has a credit of <b>{EURO(-balance)}</b>.'), body))

    dept_totals = defaultdict(Decimal)
    villa_totals = defaultdict(Decimal)
    for w in works:
        dept_totals[w.service.department.name if w.service.department_id else 'Unassigned'] += D(w.customer_charge) + D(w.additional_charges)
        villa_totals[w.house.name] += D(w.customer_charge) + D(w.additional_charges)
    for (_, _, name, category), value in material_items:
        dept_totals['Materials'] += value
        villa_totals[name] += value
    for inv in invoices:
        dept_totals[inv.department.name if inv.department_id else 'Unassigned'] += D(inv.amount)
        villa_totals[inv.house.name] += D(inv.amount)
    for p in programs:
        val = D(p.price) * _month_count(p, today)
        if val:
            dept_totals['Villa programs (not departmental)'] += val
            villa_totals[p.house.name] += val

    story.extend([Paragraph('WHERE THE INVESTMENT WENT', h2),
                  Paragraph('Charges by department and program, combining work entries, villa-linked invoices, and monthly programs.', muted),
                  HorizontalBars(sorted(dept_totals.items(), key=lambda x: -x[1]), width=doc.width),
                  Paragraph('VILLA BREAKDOWN', h2),
                  HorizontalBars(sorted(villa_totals.items(), key=lambda x: -x[1]), width=doc.width)])

    def tabular(headers, rows, widths):
        table_data = [[Paragraph(str(h), ParagraphStyle('head', parent=small, fontName=bold, textColor=colors.white)) for h in headers]]
        number_headers = {'Charge', 'Amount', 'Opening', 'Charges', 'Payments', 'Closing', 'Months'}
        number_style = ParagraphStyle('number', parent=small, alignment=TA_RIGHT)
        for row in rows:
            table_data.append([Paragraph(escape(str(_display_date(cell) if headers[index] in ('Date', 'Period / Date', 'From', 'To') else cell)).replace('\n', '<br/>'),
                                         number_style if headers[index] in number_headers else small) for index, cell in enumerate(row)])
        if len(table_data) == 1:
            table_data.append([Paragraph('No records', small)] + [''] * (len(headers) - 1))
        tab = Table(table_data, colWidths=_statement_col_widths(widths, doc.width), repeatRows=1, hAlign='LEFT')
        tab.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), NAVY),
                                 ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, PAPER]),
                                 ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                 ('LINEBELOW', (0, 0), (-1, 0), 0.5, GOLD),
                                 ('LEFTPADDING', (0, 0), (-1, -1), 7),
                                 ('RIGHTPADDING', (0, 0), (-1, -1), 7),
                                 ('TOPPADDING', (0, 0), (-1, -1), 7),
                                 ('BOTTOMPADDING', (0, 0), (-1, -1), 7)]))
        return tab

    story.append(Paragraph('DETAILED WORK STATEMENT', h2))
    story.append(Paragraph('Daily work rows combine hours and historical customer charges by villa, service and project; additional purchases appear below their grouped work.', muted))
    from .models import StorageProduct
    labels = dict(StorageProduct.Category.choices)
    groups = _activity_groups(works, [(day.isoformat(), name, labels.get(category, category), "", "Materials", EURO(value)) for (day, _, name, category), value in material_items])
    work_rows = [row for group in sorted(groups, key=lambda g: (g[0][0], g[0][1], g[0][2])) for row in group]
    story.append(tabular(['Date', 'Villa', 'Service', 'Hours', 'Work performed', 'Charge'],
                         work_rows, [64, 75, 88, 43, 120, 91]))

    story.append(Paragraph('VILLA PROGRAMS', h2))
    story.append(Paragraph('Monthly programs are charged in full for each overlapping calendar month; no proration. Programs without a start date are excluded.', muted))
    program_rows = [(p.house.name, p.get_program_type_display(),
                     str(p.start_date or 'Not set'), str(p.end_date or 'Ongoing'),
                     str(_month_count(p, today)), EURO(D(p.price) * _month_count(p, today))) for p in programs]
    story.append(tabular(['Villa', 'Program', 'From', 'To', 'Months', 'Charge'],
                         program_rows, [88, 99, 83, 83, 47, 81]))

    story.append(Paragraph('VILLA-LINKED SUPPLIER INVOICES', h2))
    story.append(Paragraph('These expenses are included in customer charges to match the current dashboard calculation. Confirm that all such invoices are reimbursable before sharing externally.', muted))
    invoice_rows = [(i.invoice_date.isoformat(), i.invoice_number, i.supplier.name,
                     i.house.name, i.department.name, EURO(i.amount)) for i in invoices]
    story.append(tabular(['Date', 'Invoice #', 'Supplier', 'Villa', 'Department', 'Amount'],
                         invoice_rows, [70, 83, 100, 78, 85, 65]))

    story.append(Paragraph('PAYMENT HISTORY', h2))
    pay_rows = [(p.payment_date.isoformat(), (p.invoice.invoice_number if p.invoice_id else (p.reference if p.reference else 'Account payment')), p.notes or '—', EURO(p.amount)) for p in payments]
    story.append(tabular(['Date', 'Reference', 'Notes', 'Amount'], pay_rows, [84, 112, 190, 95]))
    story.extend([Spacer(1, 18), Paragraph('NOTES ON THIS STATEMENT', h2),
                  Paragraph('Balances are calculated as recorded work charges + additional charges + villa-linked supplier invoices + dated monthly villa programs - customer payments. '
                            'All customer payments reduce the combined account balance. '
                            'Future-dated entries are excluded. The attached invoices are supporting source documents, not proof of payment. '
                            'This is a management statement, not a tax invoice.', muted)])
    doc.build(story)
    return buffer.getvalue()



def _build_monthly_pdf(customer, villas, works, invoices, programs, payments, today,
               period_start=None, opening_balance=Decimal('0'), check_activities=None, split=None, language=None):
    """Monthly customer statement. Backward compatible with older overview exports."""
    language = _statement_language(customer, language)
    tr = lambda value: _statement_text(value, language)
    regular, bold = _font_names()
    period_start = period_start or today.replace(day=1)
    period_label = period_start.strftime('%m/%Y')
    buffer = BytesIO()
    doc = BaseDocTemplate(buffer, pagesize=A4, leftMargin=42, rightMargin=42,
                          topMargin=97, bottomMargin=56,
                          title=f'{period_label} statement - {customer.name}')
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    def page(canvas, document):
        _statement_brand_header(canvas, document, regular, bold, f'{tr("BILLING PERIOD")}  {period_label}', language=language)

    doc.addPageTemplates(PageTemplate(id='statement', frames=frame, onPage=page))
    title = ParagraphStyle('title', fontName=bold, fontSize=22, leading=26,
                           textColor=NAVY, spaceAfter=5)
    h2 = ParagraphStyle('h2', fontName=bold, fontSize=12, leading=16,
                        textColor=NAVY, spaceBefore=10, spaceAfter=6, keepWithNext=True)
    body = ParagraphStyle('body', fontName=regular, fontSize=9, leading=15,
                          textColor=NAVY, spaceAfter=9)
    small = ParagraphStyle('small', fontName=regular, fontSize=8, leading=11,
                           textColor=NAVY)
    muted = ParagraphStyle('muted', fontName=regular, fontSize=8, leading=12,
                           textColor=MUTED, spaceAfter=9)
    story = [
        Paragraph(tr('Account statement'), title),
        Paragraph(escape(customer.name), ParagraphStyle('customer', parent=h2,
                                                         fontSize=15, leading=20, spaceBefore=0)),
    ]

    work_total = sum((D(w.customer_charge) for w in works), Decimal('0'))
    additional_total = sum((D(w.additional_charges) for w in works), Decimal('0')) + sum((D(r[-1].replace(' EUR', '').replace(',', '')) for r in (check_activities or []) if (r[3] == '' and r[4] == 'Materials')), D(0))
    invoice_total = sum((D(i.amount) for i in invoices), Decimal('0'))
    program_items = [(p, D(p.price)) for p in programs
                     if p.start_date and p.start_date <= today
                     and (p.end_date is None or p.end_date >= period_start)]
    program_total = sum((value for _, value in program_items), Decimal('0'))
    paid = sum((D(p.amount) for p in payments), Decimal('0'))
    # Supplier invoices are pass-through amounts: do not apply VAT again.
    work_total += _extra_row_total(check_activities or [])
    taxable_charges = work_total + program_total
    net_charges, vat_charges, gross_taxable_charges = _vat_parts(taxable_charges, customer)
    communal = (split or {}).get("communal", {})
    communal_total = sum(communal.values(), D(0))
    gross_charges = gross_taxable_charges + additional_total + invoice_total + communal_total
    # Opening balance uses the same customer pricing convention as this month.
    closing = opening_balance + gross_charges - paid

    def tabular(headers, rows, widths, total_row=False, highlighted_rows=None, footer_count=0):
        head_style = ParagraphStyle('head', parent=small, fontName=bold,
                                    textColor=colors.white)
        head_number = ParagraphStyle('head_number', parent=head_style, alignment=TA_RIGHT)
        table_data = [[Paragraph(escape(tr(h)), head_number if h in ('Charge', 'Amount', 'Opening', 'Charges', 'Payments', 'Closing', 'Months') else head_style) for h in headers]]
        number_headers = {'Charge', 'Amount', 'Opening', 'Charges', 'Payments', 'Closing', 'Months'}
        number_style = ParagraphStyle('number', parent=small, alignment=TA_RIGHT)
        def display_cell(header, cell):
            if header in ('Date', 'Period / Date', 'From', 'To'):
                return _display_date(cell)
            if header in number_headers:
                return _statement_amount(cell, language)
            if header in ('Service', 'Service / Monthly Fee', 'Units'):
                return tr(cell)
            if header == 'Notes':
                if cell == 'Materials / purchases':
                    return tr(cell)
                if language == 'el' and str(cell).startswith('DEYAP'):
                    return 'ΔΕΥΑΠ' + str(cell)[5:]
            return cell

        for row in rows:
            table_data.append([Paragraph(escape(str(display_cell(headers[index], cell))).replace('\n', '<br/>'),
                                         number_style if headers[index] in number_headers else small) for index, cell in enumerate(row)])
        if len(table_data) == 1:
            table_data.append([Paragraph(tr('No records'), small)] + [''] * (len(headers) - 1))
        if footer_count:
            footer_label = ParagraphStyle('footer_label', parent=small, fontName=bold)
            footer_value = ParagraphStyle('footer_value', parent=number_style, fontName=bold)
            final_label = ParagraphStyle('final_label', parent=footer_label, textColor=colors.white, fontSize=10, leading=14)
            final_value = ParagraphStyle('final_value', parent=footer_value, textColor=colors.white, fontSize=10, leading=14)
            for i, row in enumerate(rows[-footer_count:], start=len(table_data)-footer_count):
                final = i == len(table_data)-1
                table_data[i][0] = Paragraph(escape(tr(row[0])), final_label if final else footer_label)
                table_data[i][-1] = Paragraph(escape(_statement_amount(row[-1], language)), final_value if final else footer_value)
        tab = Table(table_data, colWidths=_statement_col_widths(widths, doc.width), repeatRows=1, hAlign='LEFT')
        tab.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), NAVY),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, PAPER]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LINEBELOW', (0, 0), (-1, 0), 0.5, GOLD),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LINEBELOW', (0, 1), (-1, -1), 0.25, HAIRLINE),
        ]))
        for index in (highlighted_rows or []):
            tab.setStyle(TableStyle([
                ('BACKGROUND', (0, index), (-1, index), WARM),
            ]))
        if footer_count:
            first_footer = len(table_data) - footer_count
            last_footer = len(table_data) - 1
            tab.setStyle(TableStyle([
                ('BACKGROUND', (0, first_footer), (-1, last_footer), PAPER),
                ('NOSPLIT', (0, first_footer), (-1, last_footer)),
                *[('SPAN', (0, i), (-2, i)) for i in range(first_footer, last_footer + 1)],
                ('LINEABOVE', (0, first_footer), (-1, first_footer), 1.6, NAVY),
                ('TOPPADDING', (0, first_footer), (-1, first_footer), 7),
                ('LINEABOVE', (0, last_footer), (-1, last_footer), 0.8, GREEN),
                ('BACKGROUND', (0, last_footer), (-1, last_footer), NAVY),
                ('TOPPADDING', (0, last_footer), (-1, last_footer), 7),
                ('BOTTOMPADDING', (0, last_footer), (-1, last_footer), 7),
            ]))
        return tab

    story.append(Paragraph(tr('Services & charges'), h2))
    rows = []
    show_villa = len(villas) > 1
    for p, value in sorted(program_items, key=lambda x: (x[0].house.name, str(x[0].program_type))):
        row = (period_label, p.house.name,
               _statement_program_label(p, language), 'Monthly',
               '', EURO(value))
        rows.append(row if show_villa else (row[0], *row[2:]))
    program_row_count = len(rows)
    for row in _statement_activity_rows(works, check_activities or []):
        rows.append(row if show_villa else (row[0], *row[2:]))
    # Program rows use light grey; a ruled footer separates totals from entries.
    entry_total = program_total + work_total
    entry_net, entry_vat, entry_gross = _vat_parts(entry_total, customer)
    show_vat = not customer.is_confidential
    footer_count = (6 if show_vat else 5) + int(bool(communal_total))
    if show_villa:
        rows.extend([
            ('SUBTOTAL', '', '', '', '', EURO(entry_net + additional_total)),
            *([(f'VAT {VAT_RATE:.0%}', '', '', '', '', EURO(entry_vat))] if show_vat else []),
            ('SUPPLIER INVOICES', '', '', '', '', EURO(invoice_total)),
            *([('COMMUNAL EXPENSES', '', '', '', '', EURO(communal_total))] if communal_total else []),
            ('PREVIOUS AMOUNT', '', '', '', '', EURO(opening_balance)),
            ('PAYMENTS THIS MONTH (-)', '', '', '', '', EURO(-paid)),
            ('AMOUNT DUE' if closing >= 0 else 'CREDIT BALANCE', '', '', '', '', EURO(closing)),
        ])
        story.append(tabular(['Period / Date', 'Villa', 'Service / Monthly Fee', 'Units',
                              'Notes', 'Charge'],
                             rows, [70, 69, 100, 45, 99, 98], footer_count=footer_count,
                             highlighted_rows=range(1, program_row_count + 1)))
    else:
        rows.extend([
            ('SUBTOTAL', '', '', '', EURO(entry_net + additional_total)),
            *([(f'VAT {VAT_RATE:.0%}', '', '', '', EURO(entry_vat))] if show_vat else []),
            ('SUPPLIER INVOICES', '', '', '', EURO(invoice_total)),
            *([('COMMUNAL EXPENSES', '', '', '', EURO(communal_total))] if communal_total else []),
            ('PREVIOUS AMOUNT', '', '', '', EURO(opening_balance)),
            ('PAYMENTS THIS MONTH (-)', '', '', '', EURO(-paid)),
            ('AMOUNT DUE' if closing >= 0 else 'CREDIT BALANCE', '', '', '', EURO(closing)),
        ])
        story.append(tabular(['Period / Date', 'Service / Monthly Fee', 'Units',
                              'Notes', 'Charge'],
                             rows, [82, 124, 52, 124, 99], footer_count=footer_count,
                             highlighted_rows=range(1, program_row_count + 1)))

    if invoices:
        story.append(Paragraph(tr('SUPPLIER INVOICES DETAIL'), h2))
        story.append(tabular(['Invoice number', 'Date', 'Amount'],
                             [(i.invoice_number, i.invoice_date.isoformat(), EURO(i.amount)) for i in invoices],
                             [190, 130, 161]))
    # Only show the villa chart for customers who actually own multiple villas.
    if len(villas) > 1:
        villa_totals = defaultdict(lambda: Decimal('0'))
        for w in works:
            villa_totals[w.house.name] += D(w.customer_charge) + D(w.additional_charges)
        for r in (check_activities or []):
            if (r[3] == '' and r[4] == 'Materials') or (r[2].startswith('Extra Check - ') and r[3] == 'Flat fee'):
                villa_totals[r[1]] += D(r[-1].replace(' EUR', '').replace(',', ''))
        for i in invoices:
            villa_totals[i.house.name] += D(i.amount)
        for p, value in program_items:
            villa_totals[p.house.name] += value
        from reportlab.platypus import KeepTogether
        for villa in villas:
            if communal.get(villa.pk):
                villa_totals[villa.name] += communal[villa.pk]
        ordered = sorted(villa_totals.items(), key=lambda x: -x[1])
        for offset in range(0, max(1, len(ordered)), 10):
            story.append(KeepTogether([
                Paragraph(tr('VILLA BREAKDOWN'), h2),
                HorizontalBars(ordered[offset:offset+10], width=doc.width, language=language),
            ]))

    doc.build(story)
    return buffer.getvalue()


def _period_bounds(month):
    """Validate YYYY-MM and return inclusive start and exclusive next-month boundary."""
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', str(month or '')):
        raise ValidationError('Month must use YYYY-MM, for example 2026-11.')
    start = date(int(month[:4]), int(month[5:]), 1)
    if start.month == 12:
        next_month = date(start.year + 1, 1, 1)
    else:
        next_month = date(start.year, start.month + 1, 1)
    return start, next_month


def _program_active(program, start, next_month):
    return (program.start_date is not None
            and program.start_date < next_month
            and (program.end_date is None or program.end_date >= start))


def construction_projects_for_month(customer, month):
    """Projects relevant to the selected month, kept separate from normal billing."""
    from .models import SpecialProject

    start, next_month = _period_bounds(month)
    cutoff = min(timezone.localdate(), next_month - timedelta(days=1))
    if cutoff < start:
        return SpecialProject.objects.none()

    work_ids = WorkEntry.objects.filter(
        special_project__isnull=False, work_date__range=(start, cutoff)
    ).values("special_project_id")
    invoice_ids = Invoice.objects.filter(
        special_project__isnull=False, invoice_date__range=(start, cutoff)
    ).values("special_project_id")
    payment_ids = CustomerPayment.objects.filter(
        invoice__special_project__isnull=False, payment_date__range=(start, cutoff)
    ).values("invoice__special_project_id")

    active_in_month = (
        Q(status__in=("accepted", "in_progress", "completed"))
        & (Q(start_date__lte=cutoff) |
           Q(start_date__isnull=True, created_at__date__lte=cutoff))
        & (Q(completion_date__isnull=True) | Q(completion_date__gte=start))
    )

    return SpecialProject.objects.filter(
        house__customer=customer, house__is_company_property=False
    ).filter(
        active_in_month | Q(pk__in=work_ids) | Q(pk__in=invoice_ids) |
        Q(pk__in=payment_ids)
    ).select_related("house__customer").order_by("title", "pk")


def prepare_archive_pool_visits(month):
    """Register due visits once for the archive month, not once per customer."""
    start, next_month = _period_bounds(month)
    cutoff = min(timezone.localdate(), next_month - timedelta(days=1))
    if cutoff < start:
        return
    house_ids = list(House.objects.filter(
        customer__isnull=False, is_company_property=False
    ).values_list("pk", flat=True))
    if house_ids:
        generate_pool_maintenance_for_period(
            house_ids=house_ids, start=start, through_date=cutoff,
        )


def program_shares(members, gross):
    """Same cent rounding and house-ID tie break for plot and customer PDFs."""
    weights = [m.xiliosta for m in members]
    if not weights or min(weights) <= 0 or sum(weights) != 1000:
        return {}
    cents = int(gross * 100)
    exact = [Decimal(cents) * w / 1000 for w in weights]
    parts = [int(value) for value in exact]
    for i in sorted(range(len(parts)), key=lambda i: exact[i] - parts[i], reverse=True)[:cents-sum(parts)]:
        parts[i] += 1
    return {m.house_id: Decimal(amount)/100 for m, amount in zip(members, parts)}


def communal_ledger(cutoff):
    """Read-only monthly gross allocations. Build once per batch, never post duplicate charges."""
    from .models import GroupedVilla, GroupedVillaUtilityBill
    from django.db.models import Sum
    from django.db.models.functions import TruncMonth
    ledger = defaultdict(lambda: defaultdict(Decimal))
    shared = dict(grouped_villa__isnull=False, grouped_as_normal=False,
                  shared_batch_id__isnull=False, ownership="customer",
                  house__is_company_property=False, house__customer__isnull=False)
    works = WorkEntry.objects.filter(**shared, work_date__lte=cutoff).order_by().values(
        "house_id", "grouped_villa_id", period=TruncMonth("work_date")
    ).annotate(fee=Sum("customer_charge"), extras=Sum("additional_charges"))
    for row in works:
        ledger[row["house_id"]][row["period"]] += _vat_parts(row["fee"])[2] + D(row["extras"])
    for house, day, amount in Invoice.objects.filter(**shared, invoice_date__lte=cutoff).values_list(
            "house_id", "invoice_date", "amount"):
        ledger[house][day.replace(day=1)] += amount
    for bill in GroupedVillaUtilityBill.objects.filter(invoice_date__lte=cutoff):
        for share, amount in bill.allocated_amounts():
            ledger[share["house_id"]][bill.invoice_date.replace(day=1)] += amount
    for group in GroupedVilla.objects.prefetch_related("members","programs"):
        members = sorted(group.members.all(), key=lambda m: m.house_id)
        fees = defaultdict(Decimal)
        for program in group.programs.all():
            if program.start_date > cutoff:
                continue
            period = program.start_date.replace(day=1)
            while period <= min(program.end_date or cutoff, cutoff):
                fees[period] += program.price
                period = (period + timedelta(days=32)).replace(day=1)
        for period, fee in fees.items():
            for house, amount in program_shares(members, _vat_parts(fee)[2]).items():
                ledger[house][period] += amount
    return ledger


def export_customer_statement(customer, month=None, output_format="zip", language=None, pool_prepared=False, only_if_due=False, ledger=None):
    """Generate a monthly statement. Archive callers may skip accounts with no amount due."""
    today = timezone.localdate()
    month = month or today.strftime('%Y-%m')
    start, next_month = _period_bounds(month)
    # Financial transactions and other checks stop at today; pool schedule rows can extend to month end.
    cutoff = min(today, next_month - timedelta(days=1))
    villas = list(House.objects.filter(customer=customer, is_company_property=False).order_by('name'))
    villa_ids = [v.pk for v in villas]

    # Construction projects are billed separately from monthly villa management.
    works = list(WorkEntry.objects.filter(
        ownership="customer", house_id__in=villa_ids, work_date__gte=start, work_date__lte=cutoff, special_project__isnull=True
    ).exclude(grouped_villa__isnull=False, grouped_as_normal=False).select_related('house', 'service__department', 'special_project', 'extra_check').order_by('work_date', 'pk'))
    invoices = list(Invoice.objects.filter(
        ownership="customer", house_id__in=villa_ids, invoice_date__gte=start, invoice_date__lte=cutoff, special_project__isnull=True
    ).exclude(grouped_villa__isnull=False, grouped_as_normal=False).select_related('house', 'department', 'supplier').order_by('invoice_date', 'pk'))
    programs = list(VillaProgram.objects.filter(
        house_id__in=villa_ids
    ).select_related('house').order_by('house__name', 'start_date', 'pk'))
    active_programs = [p for p in programs if _program_active(p, start, next_month)
                       and p.start_date <= cutoff]
    payments = list(CustomerPayment.objects.filter(
        customer=customer, payment_date__gte=start, payment_date__lte=cutoff
    ).exclude(invoice__special_project__isnull=False).order_by('payment_date', 'pk'))

    # Opening balance uses every historical charge/payment before this month.
    old_work = WorkEntry.objects.filter(
        ownership="customer", house_id__in=villa_ids, work_date__lt=start, special_project__isnull=True
    ).exclude(grouped_villa__isnull=False, grouped_as_normal=False).values_list('customer_charge', flat=True)
    old_additional = WorkEntry.objects.filter(
        ownership="customer", house_id__in=villa_ids, work_date__lt=start, special_project__isnull=True
    ).exclude(grouped_villa__isnull=False, grouped_as_normal=False).values_list('additional_charges', flat=True)
    old_invoices = Invoice.objects.filter(
        ownership="customer", house_id__in=villa_ids, invoice_date__lt=start, special_project__isnull=True
    ).exclude(grouped_villa__isnull=False, grouped_as_normal=False).values_list('amount', flat=True)
    old_payments = list(CustomerPayment.objects.filter(customer=customer, payment_date__lt=start)
                        .exclude(invoice__special_project__isnull=False))
    # All recorded customer receipts reduce the same account balance.
    old_paid = sum((D(p.amount) for p in old_payments), D(0))
    paid = sum((D(p.amount) for p in payments), D(0))
    old_programs = Decimal('0')
    for program in programs:
        if program.start_date and program.start_date < start:
            old_programs += D(program.price) * _month_count(
                program, start - timedelta(days=1))
    historical_taxable_charges = (
        sum((D(v) for v in old_work), Decimal('0')) + old_programs
        + extra_check_total(villa_ids, end=start - timedelta(days=1))
    )
    historical_invoice_total = sum((D(v) for v in old_invoices), Decimal('0'))
    if ledger is None:
        ledger = communal_ledger(cutoff)
    communal = {hid: ledger.get(hid, {}).get(start, D(0)) for hid in villa_ids}
    previous_communal = sum((amount for hid in villa_ids
                             for period, amount in ledger.get(hid, {}).items() if period < start), D(0))
    opening_balance = (
        previous_communal + _vat_parts(historical_taxable_charges, customer)[2]
        + sum((D(v) for v in old_additional), Decimal('0'))
        + material_total(villa_ids, cutoff=start - timedelta(days=1))
        + historical_invoice_total
        - old_paid
    )

    service_charges = _vat_parts(sum((D(w.customer_charge) for w in works), D(0)) + sum((D(p.price) for p in active_programs), D(0)) + extra_check_total(villa_ids, start, cutoff), customer)[2] + sum((D(w.additional_charges) for w in works), D(0))
    service_charges += material_total(villa_ids, start, cutoff)
    invoice_charges = sum((D(i.amount) for i in invoices), D(0))
    charges = service_charges + invoice_charges + sum(communal.values(), D(0))
    closing = opening_balance + charges - paid
    if output_format == "balance":
        # Reuse the statement's exact balance calculation without making PDFs/ZIPs.
        # Payments are conservatively applied to the previous balance first.
        previous_remaining = max(D(0), min(opening_balance - paid, closing))
        return {
            "previous_amount": str(_money(opening_balance)),
            "amount_due": str(_money(max(D(0), closing))),
            "previous_remaining": str(_money(previous_remaining)),
            "payments_this_month": str(_money(paid)),
        }
    if only_if_due and _money(closing) <= 0:
        return None
    raw_rows = [('Customer account', opening_balance, charges, paid, closing)]
    split = {'communal': communal, 'rows': [(r[0], *(EURO(v) for v in r[1:])) for r in raw_rows], 'raw_rows': raw_rows, 'outstanding': max(D(0), closing)}
    material_rows = [(day.isoformat(), name, category, '', '', EURO(amount))
                     for (day, house_id, name, category), amount in material_groups(villa_ids, start, cutoff)]
    from .models import StorageProduct
    labels = dict(StorageProduct.Category.choices)
    english = dict(paper='Paper products', cleaning='Cleaning products', disinfectant='Disinfectants', laundry='Laundry products', hygiene='Personal hygiene', bags='Garbage bags', accessories='Cleaning accessories', equipment='Cleaning equipment', pool='Pool chemicals', pool_equipment='Pool equipment', garden='Garden supplies', maintenance='Maintenance materials', other='Other materials')
    material_rows = [(r[0], r[1], english.get(r[2], labels.get(r[2], r[2])), '', 'Materials', r[5]) for r in material_rows]
    check_activities = _customer_check_activity(
        villa_ids, start, cutoff, pool_through_date=next_month - timedelta(days=1),
        pool_prepared=pool_prepared,
    ) + material_rows + _extra_check_rows(villa_ids, start, cutoff)
    if output_format == 'excel':
        sheets = _statement_sheets(customer, start, opening_balance, works, invoices,
                                   active_programs, payments, check_activities, villas=villas, split=split)
        response = HttpResponse(_statement_xlsx(sheets), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = f'attachment; filename="Customer_{customer.pk}_Statement_{month}.xlsx"'
        response['Cache-Control'] = 'private, no-store'
        return response
    pdf = _build_monthly_pdf(customer, villas, works, invoices, active_programs,
                     payments, cutoff, period_start=start,
                      opening_balance=opening_balance,
                      check_activities=check_activities, split=split, language=language)
    if output_format == 'pdf':
        response = HttpResponse(pdf, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="Customer_{customer.pk}_Statement_{month}.pdf"'
        response['Cache-Control'] = 'private, no-store'
        return response
    sheets = _statement_sheets(customer, start, opening_balance, works, invoices,
                               active_programs, payments, check_activities, villas=villas, split=split)
    excel = _statement_xlsx(sheets)
    output = BytesIO()
    prefix = f'Customer_{customer.pk}_{_safe(customer.name)}_{month}'
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        archive.writestr(f'{prefix}/Customer_Statement_{month}.pdf', pdf)
        archive.writestr(f'{prefix}/Customer_Statement_{month}.xlsx', excel)
        from .business_overview_export import build_customer_financial_analysis
        archive.writestr(f'{prefix}/Financial_Analysis.pdf', build_customer_financial_analysis(customer, today))
        # Construction has its own PDF(s) in the customer ZIP, not the
        # normal management statement. Only customer-facing supporting
        # invoices/receipts are included here; company costs remain private.
        from .construction_statement_export import build_construction_statement
        for project in construction_projects_for_month(customer, month):
            project_prefix = f'{prefix}/Construction Projects/{_safe(project.title)}_{project.project_number}'
            project_pdf = build_construction_statement(project, month=month)
            archive.writestr(
                f'{project_prefix}/Construction_Statement_{month}.pdf', project_pdf
            )
            project_invoices = Invoice.objects.filter(
                special_project=project, ownership="customer", house__customer=customer,
                invoice_date__range=(start, cutoff)
            ).order_by("invoice_date", "pk")
            project_payments = CustomerPayment.objects.filter(
                customer=customer, invoice__special_project=project,
                invoice__ownership="customer", payment_date__range=(start, cutoff)
            ).order_by("payment_date", "pk")

            for records, field, category in (
                (project_invoices, "attachment", "Invoices"),
                (project_payments, "receipt", "Payment Receipts"),
            ):
                for record in records:
                    attachment = getattr(record, field)
                    if not attachment or not attachment.name:
                        continue
                    try:
                        with attachment.open("rb") as source:
                            name = PurePosixPath(attachment.name.replace("\\", "/")).name
                            archive.writestr(f'{project_prefix}/{category}/{record.pk}_{_safe(name)}',
                                             source.read())
                    except (OSError, ValueError):
                        archive.writestr(f'{project_prefix}/{category}/MISSING_{record.pk}.txt',
                                         "Attachment unavailable or previously archived.\n")
        if not invoices:
            archive.writestr(f'{prefix}/Invoices/NO_INVOICES.txt',
                             'No villa-linked invoices for this billing month.\n')
        for invoice in invoices:
            if not invoice.attachment or not invoice.attachment.name:
                continue
            try:
                with invoice.attachment.open('rb') as source:
                    name = PurePosixPath(invoice.attachment.name.replace('\\', '/')).name
                    archive.writestr(
                        f'{prefix}/Invoices/{invoice.pk}_{_safe(name)}', source.read())
            except (OSError, ValueError, FileNotFoundError):
                archive.writestr(f'{prefix}/Invoices/MISSING_{invoice.pk}.txt',
                                 f'Attachment unavailable for invoice {invoice.invoice_number}.\n')
    response = HttpResponse(output.getvalue(), content_type='application/zip')
    response['Content-Disposition'] = (
        f'attachment; filename="Customer_{customer.pk}_Statement_{month}.zip"')
    response['Cache-Control'] = 'private, no-store'
    return response


def _statement_sheets(customer, start, opening, works, invoices, programs, payments, checks, villas=None, split=None):
    work = sum((D(w.customer_charge) for w in works), D(0))
    extra = sum((D(w.additional_charges) for w in works), D(0)) + sum((D(r[-1].replace(' EUR', '').replace(',', '')) for r in checks if (r[3] == '' and r[4] == 'Materials')), D(0))
    fees = sum((D(p.price) for p in programs), D(0))
    paid = sum((D(p.amount) for p in payments), D(0))
    net, vat, gross = _vat_parts(work + fees + _extra_row_total(checks), customer)
    communal_total = sum((split or {}).get("communal", {}).values(), D(0))
    def amount(v): return float(_money(v))
    rows = [[start.strftime('%m/%Y'), p.house.name, 'MONTHLY FEE: ' + p.get_program_type_display(), 'Monthly', 'Recurring monthly fee', amount(p.price)] for p in sorted(programs, key=lambda p: (p.house.name, str(p.program_type)))]
    for r in _statement_activity_rows(works, checks):
        rows.append([*r[:-1], float(r[-1].replace(' EUR', '').replace(',', '')) if r[-1] else None])
    rows.extend([[label, '', '', '', '', amount(value)] for label, value in [
        ('SUBTOTAL', net + extra), *([(f'VAT {VAT_RATE:.0%}', vat)] if not customer.is_confidential else []), ('SUPPLIER INVOICES', sum((D(i.amount) for i in invoices), D(0))), *([('COMMUNAL EXPENSES', communal_total)] if communal_total else []), ('PREVIOUS AMOUNT', opening),
        ('PAYMENTS THIS MONTH (-)', -paid), ('TOTAL', opening + communal_total + gross + extra + sum((D(i.amount) for i in invoices), D(0)) - paid)]])
    headers = ['Period / Date', 'Villa', 'Service / Monthly Fee', 'Units', 'Notes', 'Charge (EUR)']
    if villas is not None and len(villas) <= 1:
        headers.pop(1)
        rows = [[r[0], *r[2:]] for r in rows]
    result = [{'name': 'Monthly work statement', 'headers': headers, 'rows': rows,
             'customer': customer.name, 'month': start.strftime('%m/%Y'),
             'program_count': len(programs)}]
    if split:
        result.append({'name':'Invoice reimbursements','headers':['Invoice number','Date','Villa','Amount (EUR)','Details'], 'rows': [[i.invoice_number,i.invoice_date.isoformat(),i.house.name,amount(i.amount),str(i.description or '')] for i in invoices], 'customer':customer.name,'month':start.strftime('%m/%Y'),'program_count':0})
        result.append({'name':'Account balances','headers':['Account','Opening','Charges','Payments','Closing'], 'rows': [[r[0],*(amount(v) for v in r[1:])] for r in split['raw_rows']]+[['Total outstanding','','','',amount(split['outstanding'])]],'customer':customer.name,'month':start.strftime('%m/%Y'),'program_count':0})
    return result


def _statement_xlsx(sheets):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    for sheet in sheets:
        ws = wb.create_sheet(sheet['name'])
        ws.append([sheet['customer'] + ' | ' + sheet['month']])
        ws['A1'].data_type = 's'
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(sheet['headers']))
        ws['A1'].font = Font(bold=True, size=14, color='203D36')
        ws.row_dimensions[1].height = 25
        ws.append(sheet['headers'])
        for row in sheet['rows']:
            row = list(row)
            for index, header in enumerate(sheet['headers']):
                if header in ('Date', 'Period / Date') and isinstance(row[index], str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', row[index]):
                    row[index] = date.fromisoformat(row[index])
            ws.append(row)
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = 's'  # Never interpret customer text as a formula.
                elif isinstance(cell.value, date):
                    cell.number_format = 'dd/mm/yyyy'
                elif isinstance(cell.value, (int, float)):
                    cell.number_format = '#,##0.00;[Red]-#,##0.00'
                cell.alignment = Alignment(vertical='top', wrap_text=True)
        for cell in ws[2]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='203D36')
        widths = [19, 22, 33, 14, 65, 19] if len(sheet['headers']) == 6 else [19, 33, 14, 65, 19]
        for i, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = width
        from textwrap import wrap
        for row in ws.iter_rows(min_row=3):
            idx = row[0].row
            footer = idx > ws.max_row - 5
            fill = 'DDE6E1' if footer else ('E8E8E8' if idx <= 2 + sheet['program_count'] else ('F3F6F3' if idx % 2 == 0 else 'FFFFFF'))
            lines = 1
            for cell, width in zip(row, widths):
                cell.fill = PatternFill('solid', fgColor=fill)
                if footer:
                    cell.font = Font(bold=True, color='203D36')
                lines = max(lines, sum(max(1, len(wrap(line, width=max(8, int(width)-3)))) for line in str(cell.value or '').split('\n')))
            ws.row_dimensions[idx].height = min(409, max(22, 15 * lines + 6))
        ws.row_dimensions[2].height = 24
        ws.freeze_panes = 'A3'
        ws.print_area = ws.dimensions
        ws.print_title_rows = '1:2'
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = 'landscape'
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
    output = BytesIO()
    wb.save(output)
    return output.getvalue()
