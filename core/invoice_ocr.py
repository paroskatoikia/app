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
