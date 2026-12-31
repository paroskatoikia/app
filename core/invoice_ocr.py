"""Document-only invoice suggestions. Never writes financial records."""
import io
import json
import re
import unicodedata
from pathlib import Path
from datetime import datetime
from decimal import Decimal
from collections import defaultdict

MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 25_000_000
DATE = re.compile(r'(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?!\d)')
AMOUNT = re.compile(r'(?<![\d.,-])(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}(?!\d)|(?<![\d.,-])(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?!\d)')

def normalize(s):
    s = ''.join(c for c in unicodedata.normalize('NFKD', str(s or '').upper()) if not unicodedata.combining(c))
    return ' '.join(re.sub(r'[^\w]+', ' ', s).split())

def label(s):
    return normalize(s).translate(str.maketrans('ABEZHIKMNOPTYX','ΑΒΕΖΗΙΚΜΝΟΡΤΥΧ')).replace('ASIA','ΑΞΙΑ')

def ocr_layout(name):
    return json.loads(Path(__file__).with_name("ocr_layouts.json").read_text(encoding="utf-8"))[name]


def rules():
    return json.loads(Path(__file__).with_name('invoice_ocr_rules.json').read_text(encoding='utf-8'))

def inside(w, region):
    x,y = (w[1]+w[3])/2,(w[2]+w[4])/2
    a,b,c,d=region
    return a-.015<=x<=c+.015 and b-.025<=y<=d+.025

def rows(words):
    groups=[]
    for w in sorted(words,key=lambda w:(w[2]+w[4])/2):
        y=(w[2]+w[4])/2
        if groups and abs(y-groups[-1][0])<.007:
            groups[-1][1].append(w)
        else: groups.append((y,[w]))
    return [sorted(g,key=lambda w:w[1]) for _,g in groups]

def text_of(words): return ' '.join(w[0] for w in words)

def image_words(image):
    import pytesseract
    from PIL import ImageOps
    from django.conf import settings
    cmd=getattr(settings,'TESSERACT_CMD','')
    if cmd: pytesseract.pytesseract.tesseract_cmd=cmd
    if image.width*image.height>MAX_PIXELS: raise ValueError('Image too large')
    image=ImageOps.autocontrast(ImageOps.exif_transpose(image).convert('L'))
    w,h=image.size
    d=pytesseract.image_to_data(image,lang='ell+eng',config='--psm 11',output_type=pytesseract.Output.DICT,timeout=60)
    return [(t,d['left'][i]/w,d['top'][i]/h,(d['left'][i]+d['width'][i])/w,(d['top'][i]+d['height'][i])/h) for i,t in enumerate(d['text']) if t.strip()]

def document_words(data):
    from PIL import Image
    if not data or len(data)>MAX_BYTES: raise ValueError('Empty or oversized document')
    if data.startswith(b'%PDF-'):
        import pypdfium2 as pdfium
        doc=pdfium.PdfDocument(data)
        try:
            if len(doc)!=1: raise ValueError('Confirm invoice boundaries and split batch before OCR.')
            page=doc[0]
            try:
                w,h=page.get_size(); tp=page.get_textpage()
                try:
                    raw=tp.get_text_range(); result=[]
                    if len(re.findall(r'\w',raw))>=80:
                        # Group characters into words while retaining PDF coordinates.
                        current=[]
                        def flush():
                            if current:
                                result.append((''.join(c[0] for c in current),min(c[1] for c in current)/w,1-max(c[4] for c in current)/h,max(c[3] for c in current)/w,1-min(c[2] for c in current)/h)); current.clear()
                        for i in range(tp.count_chars()):
                            ch=tp.get_text_range(i,1)
                            if not ch or ch.isspace(): flush(); continue
                            box=tp.get_charbox(i)
                            if current and (abs(box[1]-current[-1][2])>8 or box[0]-current[-1][3]>5): flush()
                            current.append((ch,*box))
                        flush()
                        if len(result)>15: return result
                finally: tp.close()
                bitmap=page.render(scale=min(300/72,(MAX_PIXELS/(w*h))**.5*.97))
                try: return image_words(bitmap.to_pil())
                finally: bitmap.close()
            finally: page.close()
        finally: doc.close()
    with Image.open(io.BytesIO(data)) as im:
        if getattr(im,'n_frames',1)!=1: raise ValueError('Multi-frame image requires review')
        return image_words(im)

def money(s):
    return Decimal(s.replace('.','').replace(',','.') if s.rfind(',')>s.rfind('.') else s.replace(',',''))

def amounts(words, labels, region, aliases):
    found=set()
    for row in rows([w for w in words if inside(w,region)]):
        for i in range(len(row)):
            for j in range(i+1,min(len(row),i+8)+1):
                phrase=label(text_of(row[i:j]))
                for name in labels:
                    variants=[name]+aliases.get(name,[])
                    if phrase not in [label(v) for v in variants]: continue
                    # Standalone TOTAL must not be a prefix of VAT/quantity labels.
                    tail=text_of(row[j:]); tail=tail.strip(' :|€()')
                    if not re.match(r'\d',tail): continue
                    m=AMOUNT.match(tail)
                    if m: found.add(money(m.group()))
    return found

def dates_in(s):
    result=set()
    for m in DATE.finditer(s):
        d,mth,y=map(int,m.groups()); y=y+2000 if y<100 else y
        try: result.add(datetime(y,mth,d).date())
        except ValueError: pass
    return result

def extract(words,suppliers,own_tax_numbers=()):
    r=rules(); g=r['general']; notes=[]
    own=set(r['own_tax_numbers'])|set(own_tax_numbers)
    top=text_of([w for row in rows([w for w in words if w[2]<.16]) for w in row])
    tax=set(re.findall(r'(?<!\d)\d{9}(?!\d)',top))-own
    for profile in r["suppliers"]:
        if profile.get("id") == "paros_en_lefko":
            profile["tax_number"] = ocr_layout("paros_en_lefko")["tax_number"]
    profiles=[p for p in r['suppliers'] if p.get('tax_number') in tax or any(label(a) in label(top) for a in p['aliases'])]
    profile=profiles[0] if len(profiles)==1 else None
    def compact(value):
        return label(value).replace(' ', '')
    supplier_matches=[s for s in suppliers if re.sub(r'\D','',s.tax_number or '') in tax]
    if not supplier_matches:
        supplier_matches=[s for s in suppliers if len(compact(s.name)) >= 6 and (compact(s.name) in compact(top) or (profile and any(compact(s.name) in compact(a) or compact(a) in compact(s.name) for a in profile['aliases'])))]
    supplier=supplier_matches[0] if len(supplier_matches)==1 else None
    scanned_tax=next(iter(tax)) if len(tax)==1 else ''
    if profile and profile.get('tax_number') in tax:
        scanned_tax=profile['tax_number']
    if supplier and scanned_tax and re.sub(r'\D','',supplier.tax_number or '') not in ('',scanned_tax):
        notes.append('Supplier VAT conflicts with scanned invoice.'); supplier=None
    if not supplier: notes.append('Select existing supplier manually.')
    layouts=profile['layouts'] if profile else []
    full=(0,0,1,1); alias=g.get('label_aliases',{})
    gross=set(); payable=set(); net=set(); vat=set(); dates=set(); numbers=set()
    for layout in layouts or [dict(header_region=[0,0,1,.35],totals_region=full,gross_labels=g['gross_labels'])]:
        region=layout['totals_region']; header=layout['header_region']
        gross |= amounts(words,layout.get('gross_labels',[]),region,alias)
        payable |= amounts(words,layout.get('payable_labels',g['payable_labels']),region,alias)
        net |= amounts(words,layout.get('net_labels',[]),region,alias)
        vat |= amounts(words,layout.get('vat_labels',[]),region,alias)
        hrows=rows([w for w in words if inside(w,header)])
        for i,row in enumerate(hrows):
            line=text_of(row); dates |= dates_in(line)
            # Number adjacent to a date in the same header row, or following a number label.
            for m in DATE.finditer(line):
                before=line[:m.start()].strip(' |:')
                n=re.search(r'(?<![\w/.-])([A-ZΑ-Ω0-9]+(?:[-_][A-ZΑ-Ω0-9]+)*\d|\d)(?:\s*\|)?$',before,re.I)
                if n and len(n.group(1))<=20: numbers.add(n.group(1))
            for j,w in enumerate(row):
                if label(w[0]) in [label(v) for v in layout.get('number_labels',g['number_labels'])]:
                    candidates=row[j+1:j+2]
                    if i+1<len(hrows): candidates += [v for v in hrows[i+1] if abs((v[1]+v[3]-w[1]-w[3])/2)<.045 and v[2]-w[4]<.04]
                    for v in candidates:
                        n=v[0].strip('#:|')
                        if re.fullmatch(r'[A-ZΑ-Ω]*[-_]?\d{1,15}(?:-\d+)?',n,re.I): numbers.add(n)
    if not gross: gross=amounts(words,g['gross_labels'],full,alias)
    amount=next(iter(gross)) if len(gross)==1 else None
    if amount is None and not gross and len(payable)==len(net)==len(vat)==1 and next(iter(net))+next(iter(vat))==next(iter(payable)): amount=next(iter(payable))
    if amount is not None and len(net)==len(vat)==1 and abs(next(iter(net))+next(iter(vat))-amount)>Decimal('.02'):
        notes.append('Gross differs from net plus VAT; verify charges.'); amount=None
    if amount is not None and payable and payable!={amount}: notes.append('Payable differs from gross; verify withholding or balance.')
    if any(v in label(top) for v in map(label,['ΠΙΣΤΩΤΙΚΟ ΤΙΜΟΛΟΓΙΟ','CREDIT NOTE'])): amount=None; notes.append('Credit note requires manual handling.')
    if not amount and amount!=0: notes.append('Total missing or ambiguous.')
    if len(numbers)!=1: notes.append('Invoice number missing or ambiguous.')
    if len(dates)!=1: notes.append('Issue date missing or ambiguous.')
    return dict(suggested_supplier=supplier,suggested_supplier_name=supplier.name if supplier else profile['aliases'][0] if profile else top[:200],suggested_tax_number=scanned_tax,suggested_invoice_number=next(iter(numbers)) if len(numbers)==1 else '',suggested_invoice_date=next(iter(dates)) if len(dates)==1 else None,suggested_amount=amount,review_notes=' '.join(notes+['Verify every field and printed series against original.']))

def suggest_document(data):
    from django.conf import settings
    from .models import Supplier
    result = extract(document_words(data),list(Supplier.objects.all()),getattr(settings,'INVOICE_OWN_TAX_NUMBERS',()))
    guide = ocr_layout("paros_en_lefko")
    if (re.sub(r"\D", "", result["suggested_tax_number"] or "") == guide["tax_number"]
            and "Credit note" not in result["review_notes"] and "differs" not in result["review_notes"]):
        try:
            scan = scan_stock(data)
        except (ValueError, RuntimeError, OSError):
            return result
        if scan["verified"]:
            for key, value in (("suggested_amount",Decimal(scan["total"])),
                               ("suggested_invoice_date",datetime.fromisoformat(scan["date"]).date()),
                               ("suggested_invoice_number",scan["number"])):
                current = result[key]
                if current not in (None, "") and current != value:
                    result["review_notes"] += " Check conflicting " + key.removeprefix("suggested_").replace("_"," ") + "."
                    result[key] = None if key!="suggested_invoice_number" else ""
                else:
                    result[key] = value
                    message = {"suggested_amount":"Total missing or ambiguous.",
                               "suggested_invoice_date":"Issue date missing or ambiguous.",
                               "suggested_invoice_number":"Invoice number missing or ambiguous."}[key]
                    if message in result["review_notes"]:
                        result["review_notes"] = result["review_notes"].replace(message+" ", "")
    return result


def utility_suggestions(words):
    """Only labelled values. The user reviews the bill before any record is saved."""
    lines = [text_of(row) for row in rows(words)]
    text = normalize(" ".join(lines)).replace(" ", "")
    candidates = defaultdict(set)
    if any(key in text for key in ("ΔΕΥΑΠ", "DEYAP", "ΥΔΡΕΥΣΗΣΠΑΡΟΥ")):
        candidates["bill_type"].add("water")
    if any(key in text for key in ("ΔΕΗ", "PUBLICPOWERCORPORATION")) or re.search(r"\bDEI\b", normalize(" ".join(lines))):
        candidates["bill_type"].add("electricity")

    for i, line in enumerate(lines):
        tag = label(line)
        if re.search(r"ΠΕΡΙΟΔΟΣ (?:ΚΑΤΑΝΑΛΩΣΗΣ|ΧΡΕΩΣΗΣ|ΜΕΤΡΗΣΗΣ)|ΔΙΑΣΤΗΜΑ ΚΑΤΑΝΑΛΩΣΗΣ", tag):
            period = line if len(DATE.findall(line)) >= 2 else " ".join(lines[i:i+2])
            dates = [list(dates_in(m.group())) for m in DATE.finditer(period)]
            if len(dates) == 2 and all(dates) and dates[0][0] <= dates[1][0]:
                candidates["billing_from"].add(dates[0][0].isoformat())
                candidates["billing_to"].add(dates[1][0].isoformat())
        if re.search(r"ΗΜ(?:ΕΡΟΜΗΝΙΑ| ΝΙΑ)? ΕΚΔΟΣΗΣ", tag):
            candidates["invoice_date"].update(d.isoformat() for d in dates_in(line))
        if re.search(r"ΠΛΗΡΩΤΕΟ ΠΟΣΟ|ΠΟΣΟ ΠΛΗΡΩΜΗΣ|ΣΥΝΟΛΟ (?:ΓΙΑ ΠΛΗΡΩΜΗ|ΠΛΗΡΩΜΗΣ|ΛΟΓΑΡΙΑΣΜΟΥ)", tag):
            if "-" not in line and "ΠΙΣΤΩΤΙΚ" not in tag:
                candidates["total_amount"].update(str(money(m.group())) for m in AMOUNT.finditer(line))
        if not re.search(r"\bΚΑΤΑΝΑΛΩΣΗ\b", tag) or re.search(r"ΠΡΟΗΓ|ΗΜΕΡΗΣΙΑ|ΝΥΧΤ|ΜΕΣΗ|ΕΤΗΣΙΑ|ΙΣΤΟΡΙΚ", tag):
            continue
        normalized = unicodedata.normalize("NFKC", line.upper()).translate(str.maketrans("ΚΜΗ", "KMH"))
        for match in re.finditer(r"(?<![\d.,/-])(\d+(?:\.\d{3})*(?:,\d{1,2})?)\s*(KWH|M\s*3|ΚΥΒΙΚΑ)\b", normalized):
            kind = "electricity" if match[2] == "KWH" else "water"
            value = Decimal(match[1].replace(".", "").replace(",", "."))
            if kind == "water":
                value *= 1000  # GroupedVillaUtilityBill stores litres.
            candidates["bill_type"].add(kind)
            candidates["consumption"].add(str(value))
    return {key: sorted(values) for key, values in candidates.items() if values}


def scan_utility_page(data):
    """Use the ΔΕΗ or ΔΕΥΑΠ front-page layout when recognized, otherwise use generic OCR."""
    from PIL import Image, ImageOps
    if not data or len(data)>MAX_BYTES:
        raise ValueError("Empty or oversized document")
    rendered = None
    rotation = 0
    if data.startswith(b"%PDF-"):
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        try:
            if not len(doc):
                raise ValueError("Provide the front page of one bill.")
            page = doc[0]
            try:
                objects = list(page.get_objects())
                if (len(objects) == 1 and isinstance(objects[0], pdfium.PdfImage)
                        and objects[0].get_filters() == ["DCTDecode"]):
                    rotation = page.get_rotation()
                    data = bytes(objects[0].get_data())
                else:
                    w,h = page.get_size()
                    bitmap = page.render(scale=min(1632/w,2325/h))
                    try:
                        rendered = bitmap.to_pil().convert("L")
                    finally:
                        bitmap.close()
                if rendered is not None and len(doc) > 1:
                    # OCR only the front page. The form retains the original PDF.
                    first = pdfium.PdfDocument.new()
                    try:
                        first.import_pages(doc, pages=[0])
                        stream = io.BytesIO()
                        first.save(stream)
                        data = stream.getvalue()
                    finally:
                        first.close()
            finally:
                page.close()
        finally:
            doc.close()
    if rendered is None:
        with Image.open(io.BytesIO(data)) as original:
            if original.width * original.height > MAX_PIXELS or getattr(original,"n_frames",1)!=1:
                raise ValueError("Provide a single page.")
            rendered = ImageOps.exif_transpose(original).convert("L")
        if rotation:
            rendered = rendered.rotate(-rotation, expand=True)
    if 1.32 < rendered.width/rendered.height < 1.54:
        rendered = rendered.transpose(Image.Transpose.ROTATE_90)
    if 0.65 < rendered.width/rendered.height < 0.76:
        for kind, reader in (("electricity", _dei_front), ("water", _deyap_front)):
            guide = ocr_layout(kind)
            image = rendered.resize(tuple(guide["size"]))
            result = reader(image, guide)
            if not result:
                # A damaged date or meter row must not discard both printed totals.
                anchor = "registry" if kind=="water" else "supply_number"
                pattern = r"\d{2}-\d{4}-\d{3}" if kind=="water" else r"\d{9}-\d{3}"
                crop = image.crop(guide[anchor])
                ref = _read_panel(crop.resize((crop.width*2,crop.height*2)), digits=True)
                if re.fullmatch(pattern, ref):
                    amount = _payable(image, guide, require_two=True)
                    if amount:
                        partial = {"bill_type":[kind], "total_amount":[amount]}
                        if kind=="electricity":
                            partial["supply_number"]=[ref]
                        return partial
            if result:
                amount = _payable(image, guide)
                if amount:
                    result["total_amount"] = [amount]
                return result
    return utility_suggestions(document_words(data))


def _payable(image, guide, require_two=False):
    """Check independent printed copies. Leave contradictory readings for review."""
    from PIL import ImageOps
    values = []
    for box in guide["payable"]:
        crop = image.crop(box)
        enlarged = ImageOps.expand(crop.resize((crop.width*2,crop.height*2)),20,255)
        raw = _read_panel(enlarged, digits=True)
        if any(sign in raw for sign in "-−–"):
            return None
        value = raw.strip()
        if not AMOUNT.fullmatch(value):
            raw = _read_panel(crop)
            if any(sign in raw for sign in "-−–()"):
                return None
            value = raw.strip(" *€")
        if AMOUNT.fullmatch(value):
            values.append(money(value))
    if len(set(values))==1 and (not require_two or len(values)>=2):
        return str(values[0])
    return None


def _read_panel(image, digits=False, language="eng"):
    import subprocess
    from django.conf import settings
    stream = io.BytesIO()
    image.save(stream, "PNG")
    try:
        return subprocess.check_output(
            [getattr(settings, "TESSERACT_CMD", "") or "tesseract", "stdin", "stdout",
             "--psm", "6", "-l", language] + (["-c", "tessedit_char_whitelist=0123456789/.,-"] if digits else []),
            input=stream.getvalue(), timeout=12, stderr=subprocess.DEVNULL
        ).decode().strip()
    except subprocess.SubprocessError as exc:
        raise RuntimeError("Utility OCR failed") from exc

def _utility_deadline(page, bounds, result):
    dates = dates_in(_read_panel(page.crop(bounds), digits=True))
    if len(dates) == 1 and result.get("invoice_date"):
        due = dates.pop()
        issued = datetime.strptime(result["invoice_date"][0], "%Y-%m-%d").date()
        if 0 <= (due-issued).days <= 180:
            result["due_date"] = [due.isoformat()]


def _dei_front(page, guide):
    """Locate the five consumption rows independently of small vertical scan shifts."""
    from PIL import Image
    box = page.crop(guide["consumption_details"])
    density = box.point(lambda p: 255 if p < 155 else 0).resize((1, box.height), Image.Resampling.BOX)
    bands = []
    for y, value in enumerate(density.tobytes()):
        if value >= 6:
            if not bands or y > bands[-1][1] + 3:
                bands.append([y, y])
            bands[-1][1] = y
    lines = [(a,b) for a,b in bands if 9 <= b-a <= 26]
    if len(lines) != 5 or any(not 42 <= lines[n][0]-lines[n-1][0] <= 65 for n in range(1,5)):
        return {}
    # Re-space text to keep the printed horizontal rules out of the OCR.
    panel = Image.new("L", (760, 450), 255)
    for n, (a,b) in enumerate(lines):
        part = box.crop((0, a-3, 350, b+4))
        panel.paste(part.resize((700, part.height*2)), (20, 90*n+20))
    fields = [line.strip() for line in _read_panel(panel).splitlines() if line.strip()]
    if len(fields) != 5:
        return {}
    quantity, period, days, issued, number = fields
    usage = re.fullmatch(r"(\d+(?:\.\d{3})*)\s*kWh", quantity, re.I)
    if not usage or not re.fullmatch(r"\d{10}", number):
        return {}
    result = {"bill_type": ["electricity"], "consumption": [usage[1].replace(".", "")],
              "invoice_number": [number]}
    dates = sorted(dates_in(period))
    issue = dates_in(issued)
    if len(dates) == 2 and days.isdecimal() and (dates[1]-dates[0]).days+1 == int(days):
        result["billing_from"] = [dates[0].isoformat()]
        result["billing_to"] = [dates[1].isoformat()]
        if len(issue) == 1 and 0 <= (min(issue)-dates[1]).days <= 90:
            result["invoice_date"] = [min(issue).isoformat()]
    supply = _read_panel(page.crop(guide["supply_number"]).resize((494,104)), digits=True)
    if re.fullmatch(r"\d{9}-\d{3}", supply):
        result["supply_number"] = [supply]
    _utility_deadline(page, guide["due_date"], result)
    return result


def _deyap_front(page, guide):
    """Read the water meter and dates independently from the payment slips."""
    from PIL import Image
    boxes = [guide[key] for key in ("issue_date","invoice_number","start","end",
                                    "previous","current","usage","meter","registry")]
    panel = Image.new("L", (400, len(boxes)*82), 255)
    for i, bounds in enumerate(boxes):
        crop = page.crop(bounds)
        panel.paste(crop.resize((crop.width*2, crop.height*2)), (20, 82*i+2))
    fields = [line.strip() for line in _read_panel(panel, digits=True).splitlines() if line.strip()]
    if len(fields) != len(boxes):
        return {}
    issued, number, start, end, old, new, used, meter, registry = fields
    if not re.fullmatch(r"\d{2}-\d{4}-\d{3}", registry) or not re.fullmatch(r"\d{4,9}", number):
        return {}
    result = {"bill_type": ["water"], "invoice_number": [number]}
    if re.fullmatch(r"\d{4}-\d{4,10}", meter):
        result["meter_number"] = [meter]
    try:
        first, last, issue = [datetime.strptime(s, "%d/%m/%Y").date() for s in (start, end, issued)]
    except ValueError:
        pass
    else:
        if first <= last <= issue:
            result.update(billing_from=[first.isoformat()], billing_to=[last.isoformat()],
                          invoice_date=[issue.isoformat()])
    if all(v.isdecimal() for v in (old, new, used)) and int(new)-int(old) == int(used):
        result["consumption"] = [str(int(used)*1000)]
        result["meter_start_litres"] = [str(int(old)*1000)]
        result["meter_end_litres"] = [str(int(new)*1000)]
    _utility_deadline(page, guide["due_date"], result)
    return result


def _stock_bands(values, threshold, gap):
    spans = []
    for pos, value in enumerate(values):
        if value < threshold:
            continue
        if not spans or pos - spans[-1][1] > gap:
            spans.append([pos, pos])
        spans[-1][1] = pos
    return spans


def scan_stock(data, page_number=1):
    """Read one Paros En Lefko invoice per page. Never post receipts here."""
    from PIL import Image, ImageOps
    if not data or len(data) > MAX_BYTES or page_number < 1:
        raise ValueError("Select one invoice up to 20 MB.")
    count = 1
    if data.startswith(b"%PDF-"):
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        try:
            count = len(doc)
            if page_number > count:
                raise ValueError("Invalid invoice page.")
            page = doc[page_number - 1]
            try:
                objects = list(page.get_objects())
                if (len(objects) == 1 and isinstance(objects[0], pdfium.PdfImage)
                        and objects[0].get_filters() == ["DCTDecode"] and not page.get_rotation()):
                    data = bytes(objects[0].get_data())
                else:
                    w, h = page.get_size()
                    bitmap = page.render(scale=min(1632/w, 2325/h))
                    try:
                        data = bitmap.to_pil().convert("L")
                    finally:
                        bitmap.close()
            finally:
                page.close()
        finally:
            doc.close()
    if isinstance(data, bytes):
        with Image.open(io.BytesIO(data)) as original:
            if original.width * original.height > MAX_PIXELS:
                raise ValueError("Page too large.")
            data = ImageOps.exif_transpose(original).convert("L")
    if not 0.65 < data.width/data.height < 0.76:
        raise ValueError("Scan the whole invoice upright.")
    size = tuple(ocr_layout("paros_en_lefko")["size"])
    image = data if data.width == size[0] else data.resize(size)
    import base64
    stream = io.BytesIO()
    image.save(stream, format="JPEG", quality=88)
    return dict(_stock_table(image), pages=count, page=page_number,
                invoice_preview=base64.b64encode(stream.getvalue()).decode("ascii"))


def _stock_grid(image):
    """Match the supplier's grid even when a scan loses some vertical lines."""
    from PIL import Image, ImageOps
    # Follow the horizontal rule under the grey table header across the sheet.
    def header(im):
        points = []
        for x in range(120,1510,120):
            strip = im.crop((x-45,990,x+45,1120)).resize((1,130),Image.Resampling.BOX)
            vals = list(strip.tobytes())
            bottom = min(range(130),key=vals.__getitem__)
            if vals[bottom]<105:
                points.append((x,990+bottom))
        return points
    from statistics import median
    points = header(image)
    if len(points)>=7:
        slope = median((v-y)/(u-x) for x,y in points for u,v in points if u-x>450)
        if abs(slope+.004)>.002 and abs(slope)<.055:
            import math
            image=image.rotate(math.degrees(math.atan(slope)+.004),resample=Image.Resampling.BICUBIC,fillcolor=255)
            points=header(image)
        if len(points)>=7:
            dy=round(median(y+.004*(x-816) for x,y in points)-1053)
            if 5 < abs(dy) < 60:
                image=image.crop((0,dy,1632,dy+2324))
    if sum(image.histogram()[:85]) < 45000:
        image=ImageOps.autocontrast(image,cutoff=1)
    # Template fractions are measured from the two outer rules, not the page edges.
    guide=ocr_layout("paros_en_lefko")["edges_as_fractions_of_table_width"]
    best=None
    for threshold in (125,165,190):
        mask=image.point(lambda p:255 if p<threshold else 0)
        profile=mask.crop((0,1090,1632,1700)).resize((1632,1),Image.Resampling.BOX).tobytes()
        for strength in (65,40):
            peaks=[(a+b)//2 for a,b in _stock_bands(profile,strength,6) if b-a<=16]
            for left in [v for v in peaks if 15<v<180]:
                for right in [v for v in peaks if 1450<v<1620]:
                    if not 1350<right-left<1570:
                        continue
                    target=[round(left+(right-left)*f) for f in guide]
                    nearest=[min(peaks,key=lambda v:abs(v-t)) for t in target]
                    fitted=[v if abs(v-t)<=10 else t for v,t in zip(nearest,target)]
                    hits=sum(abs(v-t)<=10 for v,t in zip(nearest,target))
                    if best is None or hits>best[0]:
                        best=(hits,fitted)
            if best and best[0]==11:
                return image,best[1]
    if best and best[0]>=7:
        return image,best[1]
    raise ValueError("Cannot align the invoice grid. Scan the entire page with both table edges visible.")


def _stock_table(image):
    import base64
    from PIL import Image
    from decimal import ROUND_HALF_UP
    image,xs = _stock_grid(image)
    guide = ocr_layout("paros_en_lefko")
    tax = guide["tax_number"]
    if tax not in re.sub(r"\s+", "", _read_panel(image.crop(guide["tax_box"]))):
        raise ValueError("Could not verify the supplier ΑΦΜ. Use manual entry.")
    header = _read_panel(image.crop(guide["number_and_date"]))
    numbers = re.findall(r"\b\d{4,8}\b", DATE.sub("", header))
    dates = dates_in(header)
    if len(numbers) != 1 or len(dates) != 1:
        raise ValueError("Invoice number or date unclear. Rescan the full page.")

    # Locate printed rules, then find rows by product code, ignoring wrapped descriptions.
    mask = image.point(lambda p:255 if p < 125 else 0)
    def density(bounds, size):
        return mask.crop(bounds).resize(size, Image.Resampling.BOX).tobytes()
    top,bottom = guide["product_rows_y"]
    ink = density((xs[0]+70,top,xs[1]-10,bottom),(1,bottom-top))
    ys = [top+(a+b)//2 for a,b in _stock_bands(ink,22,4) if b-a>8]
    if not ys:
        raise ValueError("No readable products.")
    from PIL import ImageOps
    positions = guide["columns"]
    def cell(i,j):
        j = positions[{0:"code",3:"quantity",4:"unit_price",8:"line_net",9:"vat"}[j]]
        mid = ys[i]+round((xs[j]-160)*-.004)
        left = xs[j]+(60 if j==0 else 5)
        return image.crop((left,mid-13,xs[j+1]-5,mid+13))

    def column(j):
        panel = Image.new("L",(300,72*len(ys)),255)
        for i in range(len(ys)):
            crop = cell(i,j)
            panel.paste(crop.resize((crop.width*2,52)),(20,i*72+10))
        values = _read_panel(panel,True).split()
        # If OCR skipped a cell the following numbers may belong to other products.
        return values if len(values)==len(ys) else [""]*len(ys)

    def valid(j,v):
        if j==0:
            return re.fullmatch(r"-?\d{8}",v)
        if j==4:
            return re.fullmatch(r"\d+[.,]\d{3}",v)
        if j==9:
            return v in {"0","6","13","24"}
        return AMOUNT.fullmatch(v) and (j!=3 or money(v)>0)

    retries = 20
    def retry(i,j):
        nonlocal retries
        if not retries:
            return ""
        retries -= 1
        crop = cell(i,j)
        if j==4:
            crop=crop.crop((4,1,crop.width,crop.height-1))
        enlarged=ImageOps.expand(crop.resize((crop.width*3,crop.height*3)),16,255)
        value=_read_panel(enlarged,True).strip()
        if valid(j,value):
            return value
        # Try a higher-contrast single cell without shifting any neighbouring row.
        value = _read_panel(ImageOps.autocontrast(enlarged,cutoff=1),True).strip()
        return value if valid(j,value) else ""

    columns={j:column(j) for j in (0,3,4,8,9)}
    items=[]
    net_sum=gross_sum=Decimal(0)
    for i,y in enumerate(ys):
        values={j:col[i] if valid(j,col[i]) else retry(i,j) for j,col in columns.items()}
        code,qty,price,net,vat=(values[j] for j in (0,3,4,8,9))
        quantity=money(qty) if qty else None
        unit=money(price) if price else None
        value=money(net) if net else None
        issues=[name for j,name in ((0,"code"),(3,"quantity"),(4,"price"),(8,"net"),(9,"vat")) if not values[j]]
        if quantity and unit is not None and value is not None:
            if (unit*quantity).quantize(Decimal(".01"),ROUND_HALF_UP)!=value:
                price=retry(i,4)
                if price and (money(price)*quantity).quantize(Decimal(".01"),ROUND_HALF_UP)==value:
                    unit=money(price)
                else:
                    issues.append("mismatch")
                    unit=None
        cost=""
        if quantity and unit is not None and value is not None and vat:
            gross=value*(100+Decimal(vat))/100
            cost=(gross/quantity).quantize(Decimal(".0001"),ROUND_HALF_UP)
            gross_sum+=cost*quantity
            net_sum+=value
        def preview(right):
            stream=io.BytesIO()
            bottom=ys[i+1]-12 if i+1<len(ys) else min(1740,y+74)
            image.crop((xs[0]+4,y-15,right,bottom)).save(stream,"PNG")
            return base64.b64encode(stream.getvalue()).decode()
        items.append(dict(code=code.lstrip("-"),quantity=str(quantity) if quantity else "",
                          net_price=str(unit) if unit is not None else "",line_net=str(value) if value is not None else "",vat=vat,price=str(cost),
                          preview=preview(xs[2]-4),line_preview=preview(xs[-1]),issues=issues))
    footer=image.crop(guide["totals"])
    totals=_read_panel(footer,True).split()
    indexes = guide["totals_rows"]
    if len(totals)!=9 or not all(AMOUNT.fullmatch(totals[i]) for i in indexes.values()):
        totals=_read_panel(ImageOps.expand(footer.resize((footer.width*2,footer.height*2)),20,255),True).split()
    total=""
    verified=False
    if len(totals)==9 and all(AMOUNT.fullmatch(totals[i]) for i in indexes.values()):
        amounts={key:money(totals[i]) for key,i in indexes.items()}
        if amounts["gross"]==amounts["payable"]==amounts["net"]+amounts["vat"]:
            total=str(amounts["payable"])
            verified=(net_sum==amounts["net"] and not any(item["issues"] for item in items)
                      and gross_sum.quantize(Decimal(".01"),ROUND_HALF_UP)==amounts["gross"])
    return dict(tax=tax,supplier_name=guide["supplier"],number=numbers[0],date=dates.pop().isoformat(),
                total=total,verified=verified,items=items)
