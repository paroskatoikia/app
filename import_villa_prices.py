# Run with: python manage.py shell -c "exec(open('import_villa_prices.py', encoding='utf-8').read())"
import os
from datetime import date
from decimal import Decimal
from django.db import connection, transaction
from core.models import Customer, House, ServiceCategory, VillaServicePrice, VillaProgram

# Column order: BP, Pool, Garden, Check In - Check Out, Cleaning,
# Construction Work, Ektetamenos, Gardening, General Repairs, Hosting,
# Laundry, Pool Service, Pressure Wash, Service, Super Market, Transfer.
# '-' means leave unchanged. Accommodation and margin notes excluded.
COLUMNS = ['bp','pool','gardening','Check In - Check Out','Cleaning','Construction Work','Ektetamenos','Gardening','General Repairs','Hosting','Laundry','Pool Service','Pressure Wash','Service','Super Market','Transfer']
DATA = '''BARBARA LALAS| - - - - 15 - - - - - - - - 15 - -
BERNHARD LIONEL|180 - - - 15 - 20 - 15 - - - 15 15 - -
BOUCHENY YVES BLACK|- 100 - 80 12 - 20 15 20 80 - - 15 15 25 25
BURELLE JEAN|520 - - - 12 - 20 - - - - - 12 - 25 25
DALIT GOLDBERG|230 - - - 12 - 20 15 - - - - - 15 - -
DATTLER HENRY|180 - - - 15 - 20 - 15 - - - 15 15 25 25
GALIBERT NICOLE|420 - - - 12 - - - 15 - - - 15 12 - -
GREGO CLAUDIO|100 - - - 12 - - - - - - - - - - -
HARI MARC|160 160 160 - - - - - - - - - - - - -
HIBON GEORGE|420 - - - - - 20 12 12 - - - - - 25 25
JACQUET THIERY|420 200 730 - 15 - 20 - - - - - 15 15 25 25
JEAN-LOUIS|200 - - - - - - - - - - - - - - -
KHOURI JOE|330 - - - 15 - 20 - 15 - - - 15 - 15 15
MENNE LEONE|420 - - - 12 - 20 - 15 - - - 12 12 15 15
MEYER ULRICH|- - - 60 12 - 20 - 15 40 - - 12 - 15 15
Moison Franc Black|300 180 - 120 12 - 20 12 20 120 - - 12 - 20 20
PLATINI ELISA|150 - - - 15 - 20 - 15 - - - 15 15 25 25
POSSA MARC|- - - - 12 - - - - - - - - - - -
RANI BENOZER|320 220 - - 15 - 20 - 15 - - - 15 15 - -
REMI|580 - - - 12 - 20 - 15 - - - 12 - 20 20
SHARON|480 220 - - 15 - 20 - - - - - - - - -
Serge Weinberg Black|- - - - 12 - 20 - 20 - - - 12 15 20 20
VIALA ROMAIN Black|- 320 320 - 15 - 20 - 15 - - - 15 15 15 15
ZARIFEH LINA|320 200 - - 15 - 20 12 - - - - 15 15 - -
ΓΙΑΝΝΟΠΟΥΛΟΥ|80 - - - 12 - 20 - 15 40 - - 15 12 - 25
ΚΑΡΑΔΗΜΑ ΕΛΕΝΑ Black|- - - - 12 - - 15 - - - - 15 12 - -
ΚΟΡΔΟΥΛΗ ΒΑΛΙΑ|150 - - - 15 - - 15 15 - - - - 15 25 25
ΚΡΥΣΤΑΛΛΗΣ|- - - - 18 - - - - - - - - - - -
ΜΟΣΧΟΥΤΗΣ ΠΕΤΡΟΣ|- 100 - - - - - - - - - - - - - -
ΜΠΛΑΤΣΙΟΣ ΔΗΜΗΤΡΗΣ|- - - - - - - 15 - - - - - - - -
ΠΑΝΤΟΣ ΗΛΙΑΣ|150 - - - 15 - 20 15 15 - - - 15 15 25 25
Πετρογιαννη Ιωαννα Black|160 160 160 - 12 - 20 - 15 - - - - 12 - -
ΣΠΗΛΙΟΤΟΠΟΥΛΟΣ ΣΠΗΛΙΟΣ|120 - - - 12 - - 15 15 - - - 15 12 - -
ΣΥΝΟΔΙΝΟΥ ΤΑΤΙΑΝΑ|320 220 - - - - - 15 15 - - - - - - -
Σοφιανος Γεωργιος Black|- - - - 12 - 20 12 15 - - - 12 - 20 20
ΧΟΧΛΑΚΙΔΟΥ ΧΡΙΣΤΙΝΑ|- - - - - - - 12 - - - - - - - -'''
# For ambiguous matches, enter the exact villa ID or service ID after reviewing output.
VILLA_IDS = {}  # e.g. {'Customer name': 123}
SERVICE_IDS = {}  # e.g. {'Cleaning': 4}
START, END = date(2026,12,1), date(2027,12,1)
APPLY = os.environ.get('APPLY_VILLA_PRICES') == 'YES'
# Explicit review of uncertain readings is required before applying.
REVIEWED = os.environ.get('REVIEWED_VILLA_PRICES') == 'YES'

def run():
    print('Database:', connection.vendor, connection.settings_dict['NAME'], connection.settings_dict.get('HOST'))
    print('Mode:', 'APPLY' if APPLY else 'READ-ONLY PREVIEW')
    if APPLY and (connection.vendor != 'postgresql' or not REVIEWED):
        raise RuntimeError('Apply requires PostgreSQL and REVIEWED_VILLA_PRICES=YES.')
    errors, plan = [], []
    for line in DATA.splitlines():
        name, raw = line.split('|'); values = raw.split()
        assert len(values) == len(COLUMNS), name
        houses = House.objects.filter(customer__name__iexact=name, customer__is_confidential=True)
        if name in VILLA_IDS: houses = houses.filter(pk=VILLA_IDS[name])
        matches = list(houses)
        if len(matches) != 1:
            errors.append(f'{name}: villa match requires review: {[(h.pk,h.name) for h in matches]}'); continue
        house = matches[0]
        for i, (key, val) in enumerate(zip(COLUMNS, values)):
            if val == '-': continue
            if i < 3:
                model = VillaProgram; lookup = dict(house=house, program_type=key)
                defaults = dict(price=Decimal(val), start_date=START, end_date=END)
            else:
                services = ServiceCategory.objects.filter(name__iexact=key)
                if key in SERVICE_IDS: services = ServiceCategory.objects.filter(pk=SERVICE_IDS[key])
                matches = list(services)
                if len(matches) != 1:
                    errors.append(f'{key}: service match requires review: {[(s.pk,str(s)) for s in matches]}'); continue
                model = VillaServicePrice; lookup = dict(house=house, service=matches[0]); defaults = dict(hourly_price=Decimal(val))
            old = model.objects.filter(**lookup).first()
            before = {k:getattr(old,k) for k in defaults} if old else None
            obj = model(**lookup, **defaults) if old is None else old
            for k,v in defaults.items(): setattr(obj,k,v)
            obj.full_clean()
            print(f'{name} | villa {house.pk} {house.name} | {key}: {before} -> {defaults}')
            plan.append((model,lookup,defaults))
    if errors:
        print('\nBLOCKERS:'); print('\n'.join(sorted(set(errors))))
        raise RuntimeError('Resolve all matches before importing. No changes saved.')
    print(f'Planned records: {len(plan)}')
    if APPLY:
        with transaction.atomic():
            for model,lookup,defaults in plan: model.objects.update_or_create(**lookup,defaults=defaults)
        print('Import committed.')
    else: print('Preview complete. No changes saved.')
run()
