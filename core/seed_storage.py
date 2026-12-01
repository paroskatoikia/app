# Run with: python manage.py shell -c "exec(open('seed_storage.py', encoding='utf-8').read())"
from core.models import StorageProduct, Supplier
from django.db import transaction

# Supplier codes from visible invoice lines; quantities are deliberately not imported.
rows = '''1105|MAXI Ρολό κουζίνας 1kg|paper|roll|1
4456|MAXI Ρολό κουζίνας 350gr|paper|roll|1
3413|MAXI Χαρτί υγείας Velour 125gr|paper|roll|10
4413|Lumino Solo Ultra Χλωρίνη 1250ml|cleaning|bottle|1
4970|Doro Παχύρρευστη Χλωρίνη 1250ml|cleaning|bottle|1
5232|Viakal Antibacterial Spray 750ml|disinfectant|bottle|1
2512|Marino Γενικού καθαρισμού 1.5L|cleaning|bottle|1
5040|Doro Τζαμιών 750ml|cleaning|bottle|1
4495|View Antistatic Τζαμιών 1L|cleaning|bottle|1
2543|Bacteril AS WC 1L|cleaning|bottle|1
3097|Uni-X Expert για καμένα λίπη 1kg|cleaning|pack|1
4905|Spark Πολυκαθαριστικό 4 σε 1 750ml|cleaning|bottle|1
2822|Cif Professional Cream|cleaning|pack|1
5340|Ariel Pods Color 60 τεμ.|laundry|pack|1
5156|Ariel Υγρό 90 μεζούρες|laundry|bottle|1
5240|Lenor Soft Cotton 4L|laundry|bottle|1
4972|Doro Κρεμοσάπουνο 4L|hygiene|bottle|1
4291|Spark Extra Strong 80×110|bags|roll|1
5238|Spark Strong 80×110|bags|roll|1
5408|Sanitas Extra Strong 80×110|bags|roll|1
5081|Sanitas Μπλε με κορδόνι 70×95|bags|roll|1
5178|Intertan WC 45×55|bags|roll|1
4178|Σακούλες WC Μπίνης 50×50|bags|roll|1
3412|Tani Κορδόνι 70×90|bags|roll|1
3449|Premium Strong Μπλε 70×90|bags|roll|1
4582|Σφουγγάρι κουζίνας Βελλής|accessories|piece|1
4482|Σφουγγάρι Corina Antibacterial|accessories|piece|6
4585|Συρματοσφουγγάρι Spiral 40gr|accessories|piece|1
70|Πανί Wettex No.3|accessories|piece|1
3691|Πανί Wettex No.3 συσκευασμένο|accessories|piece|1
3318|Πανί Microfibra Moratex 36×38|accessories|piece|6
3568|Πανί Vileda PVA πράσινο|accessories|piece|1
3566|Πανί Vileda PVA μπλε|accessories|piece|1
297|Γάντια νιτριλίου μαύρα|accessories|pack|1
5058|Swiffer Dry Fresh 13 τεμ.|accessories|pack|1
3921|Swiffer Duster 5 τεμ.|accessories|pack|1
140|Σφουγγαρίστρα Microfiber 190gr|equipment|piece|1
4478|Κοντάρι μεταλλικό 130cm|equipment|piece|1
837|Κοντάρι αλουμινίου με βίδα|equipment|piece|1
938|Σκούπα μακριά τρίχα A50|equipment|piece|1
23|Φαράσι ορθοστατικό|equipment|piece|1
4584|Φαράσι ορθοστατικό Βελλής|equipment|piece|1
24|Φαράσι πλαστικό|equipment|piece|1
3967|Κουβάς Taka-Taka 15L|equipment|piece|1
4080|Κουβάς Lux με στίφτη και ρόδες|equipment|piece|1
887|Χειρολαβή τζαμοκαθαριστήρα|equipment|piece|1
438|Τζαμοκαθαριστήρας 35cm|equipment|piece|1
510172|FERRODOR 280 Πολυταμπλέτα 10kg|pool|kg|10
510159|FERRODOR 200T Ταμπλέτα χλωρίου 10kg|pool|kg|10
510165|FERRODOR 215 Υγρό μείωσης pH 30kg|pool|kg|30
5281|Κοντάρι αλουμινίου ενισχυμένο με βίδα Βελλής|equipment|piece|1
3910|Σφουγγαρίστρα Microfiber βιδωτή Moratex 200gr|equipment|piece|1
4485|Σφουγγαρίστρα Microfiber Βελλής 200gr|equipment|piece|1
5377|Lumino Solo Υγρό πιάτων Lime 450ml|cleaning|bottle|1
4500|Finess Cream Κρέμα γενικού καθαρισμού 500ml|cleaning|bottle|1
3636|Cif Υγρό τζαμιών 750ml|cleaning|bottle|1
2743|Alkon Υγρό τζαμιών 1kg|cleaning|bottle|1
5042|Doro Αφαλατικό 750ml|cleaning|bottle|1
3227|Σφουγγαρίστρα Microfiber φούστα|equipment|piece|1'''
with transaction.atomic():
    count = 0
    for line in rows.splitlines():
        code, name, category, unit, size = line.split('|')
        # Do not create duplicate suppliers or guess which existing supplier record to use.
        tax = '800325994' if category == 'pool' else '802329269'
        matches = list(Supplier.objects.filter(tax_number=tax)[:2])
        supplier = matches[0] if len(matches) == 1 else None
        code = code if category == 'pool' else f'ΕΙΔΗ-{int(code):08d}'
        if StorageProduct.objects.filter(supplier_code=code).exists():
            continue
        obj, created = StorageProduct.objects.get_or_create(name=name, defaults=dict(category=category, unit=unit, package_size=size, supplier_code=code, supplier=supplier))
        count += int(created)
    print(f'Created {count} products; no stock receipts or movements created.')
