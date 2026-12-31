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
    profiles=[p for p in r['suppliers'] if p.get('tax_number') in tax or any(label(a) in label(top) for a in p['aliases'])]
    profile=profiles[0] if len(profiles)==1 else None
    supplier_matches=[s for s in suppliers if re.sub(r'\D','',s.tax_number or '') in tax]
    if not supplier_matches and profile:
        supplier_matches=[s for s in suppliers if any(label(a)==label(s.name) or (len(label(a))>=6 and label(a) in label(s.name)) for a in profile['aliases'])]
    supplier=supplier_matches[0] if len(supplier_matches)==1 else None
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
    return dict(suggested_supplier=supplier,suggested_supplier_name=supplier.name if supplier else profile['aliases'][0] if profile else top[:200],suggested_tax_number=supplier.tax_number if supplier else profile.get('tax_number') or '' if profile else next(iter(tax)) if len(tax)==1 else '',suggested_invoice_number=next(iter(numbers)) if len(numbers)==1 else '',suggested_invoice_date=next(iter(dates)) if len(dates)==1 else None,suggested_amount=amount,review_notes=' '.join(notes+['Verify every field and printed series against original.']))

def suggest_document(data):
    from django.conf import settings
    from .models import Supplier
    return extract(document_words(data),list(Supplier.objects.all()),getattr(settings,'INVOICE_OWN_TAX_NUMBERS',()))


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
                elif len(doc) > 1:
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
    if data.startswith(b"\xff\xd8") and len(data) <= MAX_BYTES:
        with Image.open(io.BytesIO(data)) as original:
            if original.width * original.height > MAX_PIXELS:
                raise ValueError("Page too large")
            page = ImageOps.exif_transpose(original)
            if rotation:
                page = page.rotate(-rotation, expand=True)
            elif 1.32 < page.width / page.height < 1.54:
                page = page.transpose(Image.Transpose.ROTATE_90)
            if 0.65 < page.width / page.height < 0.76:
                result = _dei_front(page.convert("L").resize((1632, 2325)))
                if not result:
                    result = _deyap_front(page.convert("L").resize((1556, 2200)))
                if result:
                    return result
    return utility_suggestions(document_words(data))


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


def _dei_front(page):
    """Locate the five consumption rows independently of small vertical scan shifts."""
    from PIL import Image
    box = page.crop((1260, 1230, 1610, 1560))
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
    # ΠΟΣΟ ΠΛΗΡΩΜΗΣ, above the due date. Never use an individual charge or a credit.
    payment = _read_panel(page.crop((850, 820, 1220, 955)))
    amounts_found = list(AMOUNT.finditer(payment))
    if len(amounts_found) == 1 and "-" not in payment and "−" not in payment:
        result["total_amount"] = [str(money(amounts_found[0].group()))]
    supply = _read_panel(page.crop((588,1160,835,1212)).resize((494,104)), digits=True)
    if re.fullmatch(r"\d{9}-\d{3}", supply):
        result["supply_number"] = [supply]
    _utility_deadline(page, (850,990,1150,1064), result)
    return result


def _deyap_front(page):
    """Paros water bills. Confirm usage and both printed payable amounts."""
    from PIL import Image
    # Positions on a normalized 778 x 1100 portrait bill at double resolution.
    boxes = [
        (435,62,521,85), (596,61,660,82),                 # Issue date and number
        (470,84,554,102), (602,82,690,102),              # Consumption period
        (49,96,118,116), (151,96,229,116), (260,96,340,116),
        (571,501,662,519), (586,611,683,625),            # Bill and payment slip
        (495,127,582,142), (492,115,578,128),            # Serial and registry ID
    ]
    panel = Image.new("L", (400, len(boxes)*82), 255)
    for i, bounds in enumerate(boxes):
        crop = page.crop(tuple(x*2 for x in bounds))
        panel.paste(crop.resize((crop.width*2, crop.height*2)), (20, 82*i+2))
    fields = [line.strip() for line in _read_panel(panel, digits=True).splitlines() if line.strip()]
    if len(fields) != len(boxes):
        return {}
    issued, number, start, end, old, new, used, total, slip, meter, registry = fields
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
    _utility_deadline(page, (480,999,704,1030), result)
    if AMOUNT.fullmatch(total) and AMOUNT.fullmatch(slip) and money(total) == money(slip):
        result["total_amount"] = [str(money(total))]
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
    image = data if data.width == 1632 else data.resize((1632,2324))
    return dict(_stock_table(image), pages=count, page=page_number)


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
    guide=(0,.120,.386,.426,.519,.612,.705,.772,.866,.960,1)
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
    tax = "802329269"
    if tax not in re.sub(r"\s+", "", _read_panel(image.crop((751,230,1100,335)))):
        raise ValueError("Could not verify the supplier ΑΦΜ. Use manual entry.")
    header = _read_panel(image.crop((750,463,1170,533)))
    numbers = re.findall(r"\b\d{4,8}\b", DATE.sub("", header))
    dates = dates_in(header)
    if len(numbers) != 1 or len(dates) != 1:
        raise ValueError("Invoice number or date unclear. Rescan the full page.")

    # Locate printed rules, then find rows by product code, ignoring wrapped descriptions.
    mask = image.point(lambda p:255 if p < 125 else 0)
    def density(bounds, size):
        return mask.crop(bounds).resize(size, Image.Resampling.BOX).tobytes()
    ink = density((xs[0]+70,1061,xs[1]-10,1700),(1,639))
    ys = [1061+(a+b)//2 for a,b in _stock_bands(ink,22,4) if b-a>8]
    if not ys:
        raise ValueError("No readable products.")
    def column(j):
        panel = Image.new("L",(300,72*len(ys)),255)
        for n,y in enumerate(ys):
            mid = y+round((xs[j]-160)*-.004)
            crop = image.crop((xs[j]+(60 if j==0 else 5),mid-13,xs[j+1]-5,mid+13))
            panel.paste(crop.resize((crop.width*2,52)),(20,n*72+10))
        values = _read_panel(panel,True).split()
        if len(values) != len(ys):
            raise ValueError("Incomplete product column. No stock was added.")
        return values

    items = []
    net_sum = Decimal(0)
    gross_sum = Decimal(0)
    for i,(code,qty,price,net,vat) in enumerate(zip(*(column(j) for j in (0,3,4,8,9)))):
        if not (re.fullmatch(r"-?\d{8}",code) and AMOUNT.fullmatch(qty)
                and re.fullmatch(r"\d+[.,]\d{3}",price) and AMOUNT.fullmatch(net)
                and vat in {"0","6","13","24"}):
            raise ValueError(f"Unclear values on product row {i+1}.")
        quantity, unit, value = map(money,(qty,price,net))
        if (unit*quantity).quantize(Decimal(".01"),ROUND_HALF_UP) != value:
            # Retry a blurred price on its own. Never derive a price from the total.
            from PIL import ImageOps
            mid = ys[i]+round((xs[4]-160)*-.004)
            cell = image.crop((xs[4]+9,mid-12,xs[5]-5,mid+12))
            retry = _read_panel(ImageOps.expand(cell.resize((cell.width*3,72)),16,255),True)
            if re.fullmatch(r"\d+[.,]\d{3}",retry):
                unit = money(retry)
        if quantity <= 0 or (unit*quantity).quantize(Decimal(".01"),ROUND_HALF_UP) != value:
            raise ValueError(f"Discount or inconsistent amount on row {i+1}. Review manually.")
        gross = value*(100+Decimal(vat))/100
        cost = (gross/quantity).quantize(Decimal(".0001"),ROUND_HALF_UP)
        gross_sum += cost*quantity
        net_sum += value
        preview = io.BytesIO()
        bottom = ys[i+1]-12 if i+1<len(ys) else min(1700,ys[i]+74)
        image.crop((xs[0]+4,ys[i]-12,xs[2]-4,bottom)).save(preview,"PNG")
        items.append(dict(code=code.lstrip("-"),quantity=str(quantity),net_price=str(unit),
                          vat=vat,price=str(cost),preview=base64.b64encode(preview.getvalue()).decode()))
    totals = _read_panel(image.crop((1345,1740,1525,2115)),True).split()
    if (len(totals)!=9 or not all(AMOUNT.fullmatch(x) for x in totals)
            or net_sum != money(totals[2]) or money(totals[6]) != money(totals[8])
            or gross_sum.quantize(Decimal(".01"),ROUND_HALF_UP) != money(totals[8])):
        raise ValueError("Totals do not match the invoice. Check the original before manual entry.")
    return dict(tax=tax,number=numbers[0],date=dates.pop().isoformat(),
                total=str(money(totals[8])),items=items)
