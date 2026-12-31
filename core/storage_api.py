from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django.db import transaction, IntegrityError
from django.core.exceptions import ValidationError
from rest_framework.views import APIView
from .permissions import BusinessAccess
from rest_framework.response import Response
from .models import StorageProduct, StorageReceipt, StorageMovement, Supplier
from .material_billing import money, average_purchase_cost
from .signals import refresh_material_periods
from django.utils import timezone


def _tax_digits(value):
    import re
    return re.sub(r"\D", "", str(value or ""))


def _supplier_name(value):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(value or "").casefold()) if c.isalnum()).replace("ς", "σ")


def _supplier_matches_name(stored, scanned):
    a, b = _supplier_name(stored), _supplier_name(scanned)
    return bool(a and b and (a == b or (min(len(a), len(b)) >= 6 and (a in b or b in a))))


def _stock_code(product):
    raw = product.supplier_code.strip().upper().removeprefix("ΕΙΔΗ-")
    return raw.zfill(8) if raw.isdecimal() else ""


def _stock_name(name):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if c.isalnum())


def _suggest_name(item):
    import base64, io
    from PIL import Image
    from .invoice_ocr import _read_panel
    with Image.open(io.BytesIO(base64.b64decode(item["preview"]))) as image:
        description = image.crop((round(image.width*.32),0,image.width-3,image.height))
        try:
            return " ".join(_read_panel(description, language="ell+eng").split())[:200]
        except (OSError, RuntimeError):
            return ""


def _resolve_scanned_rows(rows, supplier):
    # The caller locks the supplier and posts the full delivery atomically.
    catalog = list(StorageProduct.objects.order_by("pk"))
    result = []
    for row in rows:
        code = str(row.get("code") or "")
        if not code:
            if row.get("new_product"):
                raise ValidationError("A new scanned product requires a supplier code.")
            result.append(row)
            continue
        if not (code.isascii() and code.isdecimal() and len(code)==8):
            raise ValidationError("Check the supplier product code.")
        matches = [p for p in catalog if p.supplier_id in (None,supplier.pk) and _stock_code(p)==code]
        if len(matches)>1 or (matches and not matches[0].active):
            raise ValidationError(f"{code}: multiple or inactive matches. Check the stock catalogue.")
        if row.get("new_product"):
            name = " ".join(str(row.get("name") or "").split())
            key = _stock_name(name)
            if not key:
                raise ValidationError(f"{code}: confirm a product name.")
            if matches:
                product = matches[0]
                if key != _stock_name(product.name):
                    raise ValidationError(f"{code}: already linked to {product.name}. Select that product.")
            else:
                duplicate = next((p for p in catalog if _stock_name(p.name)==key), None)
                if duplicate:
                    raise ValidationError(f"{name}: already exists. Select {duplicate.name} from stock.")
                product = StorageProduct(name=name, supplier=supplier, supplier_code="ΕΙΔΗ-"+code,
                    category=row["category"], unit=row["unit"], package_size=row["units"])
                product.full_clean()
                product.save()
                catalog.append(product)
        else:
            product = StorageProduct.objects.select_for_update().get(pk=row["product"],active=True)
            if matches and product.pk != matches[0].pk:
                raise ValidationError(f"{code}: already linked to {matches[0].name}. Check the product code.")
            if not matches and not product.supplier_code and product.supplier_id in (None,supplier.pk):
                product.supplier = supplier
                product.supplier_code = "ΕΙΔΗ-"+code
                product.save(update_fields=["supplier","supplier_code"])
                catalog = [product if p.pk==product.pk else p for p in catalog]
        result.append(dict(row,product=product.pk))
    return result


class StorageManagerView(APIView):
    permission_classes = [BusinessAccess]

    def get(self, request):
        try:
            cutoff = date.fromisoformat(request.query_params['date']) if request.query_params.get('date') else timezone.localdate()
            if cutoff > timezone.localdate():
                raise ValueError('Future date')
        except ValueError:
            return Response({'detail': 'Invalid movement date.'}, status=400)
        products = StorageProduct.objects.prefetch_related('storagereceipt_set', 'storagemovement_set')
        if request.query_params.get('report') == 'daily':
            # Report contains quantities only, never customer or employee identifiers.
            receipts = StorageReceipt.objects.filter(delivery_date=cutoff)
            movements = StorageMovement.objects.all()
            response = Response({
                'categories': list(StorageProduct.Category.choices),
                'units': list(StorageProduct.Unit.choices),
                'products': [dict(id=p.pk, name=p.name, category=p.category, unit=p.unit, stock=p.current_stock) for p in products],
                'receipts': [dict(product=r.product_id, date=r.delivery_date, quantity=r.quantity, units=r.units_per_package) for r in receipts],
                'movements': [dict(product=m.product_id, date=day, quantity=m.quantity, kind=m.movement_type) for m in movements if (day := m.movement_date or timezone.localtime(m.created_at).date()) == cutoff],
            })
            response['Cache-Control'] = 'private, no-store'
            return response
        return Response({
            'categories': list(StorageProduct.Category.choices), 'units': list(StorageProduct.Unit.choices),
            'products': [dict(id=p.pk, name=p.name, category=p.category, unit=p.unit, stock=p.current_stock, package_size=p.package_size, active=p.active, purchase_unit_cost=average_purchase_cost(p.pk, cutoff)) for p in products],
            'receipts': [dict(id=r.pk, product=r.product_id, supplier=r.supplier_id, invoice=r.invoice_id, date=r.delivery_date, quantity=r.quantity, units=r.units_per_package, total=r.net_total, opening=r.opening_stock) for r in StorageReceipt.objects.exclude(invoice__house__customer__is_confidential=True).exclude(invoice__special_project__house__customer__is_confidential=True)],
            'movements': [dict(id=m.pk, product=m.product_id, employee=m.employee_id, house=m.house_id, date=m.movement_date or timezone.localtime(m.created_at).date(), quantity=m.quantity, kind=m.movement_type, notes=m.notes, selling_price=m.selling_price, purchase_unit_cost=m.purchase_unit_cost, sale_total=money(m.quantity*m.selling_price) if m.selling_price is not None else None, purchase_total=money(m.quantity*m.purchase_unit_cost) if m.purchase_unit_cost is not None else None) for m in StorageMovement.objects.exclude(house__customer__is_confidential=True)],
        })

    def scan_delivery(self, request):
        from .invoice_ocr import scan_stock, MAX_BYTES
        upload = request.FILES.get("file")
        if not upload or upload.size > MAX_BYTES:
            raise ValidationError("Select an invoice up to 20 MB.")
        try:
            result = scan_stock(upload.read(), int(request.data.get("page", 1)))
        except (OSError, RuntimeError) as exc:
            raise ValidationError("Unreadable invoice. Try another scan or enter manually.") from exc
        catalog = list(Supplier.objects.all())
        tax = _tax_digits(result["tax"])
        suppliers = [s for s in catalog if tax and _tax_digits(s.tax_number) == tax]
        match_method = "tax" if suppliers else "name"
        if not suppliers:
            suppliers = [s for s in catalog if _supplier_matches_name(s.name, result.get("supplier_name"))]
        supplier = suppliers[0] if len(suppliers)==1 else None
        result["supplier"] = supplier.pk if supplier else None
        result["supplier_match_method"] = match_method
        result["supplier_tax_missing"] = bool(supplier and not _tax_digits(supplier.tax_number))
        result["supplier_tax_conflict"] = bool(supplier and _tax_digits(supplier.tax_number) and _tax_digits(supplier.tax_number) != tax)
        if result["supplier_tax_conflict"]:
            result["supplier"] = None
        result["scanned_supplier_name"] = result.get("supplier_name", "")
        result["supplier_name"] = supplier.name if supplier else result.get("supplier_name", "")
        result["supplier_match_count"] = len(suppliers)
        by_code = {}
        for product in StorageProduct.objects.filter(active=True).only("pk","supplier_code","supplier_id"):
            if product.supplier_id and product.supplier_id != result["supplier"]:
                continue
            code = _stock_code(product)
            if code:
                by_code.setdefault(code, []).append(product.pk)
        for item in result["items"]:
            matches = by_code.get(item["code"], [])
            item["product"] = matches[0] if len(matches)==1 else None
            if not matches:
                item["name"] = _suggest_name(item)
                item["new_product"] = True
        return Response(result, headers={"Cache-Control":"private, no-store"})

    def post(self, request):
        d = request.data
        try:
            if d.get("action") == "scan_delivery":
                return self.scan_delivery(request)
            with transaction.atomic():
                action = d.get('action')
                if action == 'product':
                    p = StorageProduct(name=d['name'].strip(), category=d['category'], unit=d['unit'])
                    p.full_clean(); p.save()
                elif action == 'receive':
                    supplier = Supplier.objects.select_for_update().get(pk=d['supplier'])
                    marker = ""
                    if d.get("scan_number"):
                        number = str(d["scan_number"])
                        tax = _tax_digits(d.get("scan_tax"))
                        stored_tax = _tax_digits(supplier.tax_number)
                        if not number.isdecimal() or tax != "802329269":
                            raise ValidationError("Verify the scanned supplier and number.")
                        if stored_tax and stored_tax != tax:
                            raise ValidationError("Supplier VAT number conflicts with the scanned invoice.")
                        if not stored_tax:
                            if not _supplier_matches_name(supplier.name, d.get("scan_supplier_name")):
                                raise ValidationError("Verify the scanned supplier name.")
                            if d.get("update_supplier_tax") is True:
                                if any(_tax_digits(s.tax_number) == tax for s in Supplier.objects.exclude(pk=supplier.pk)):
                                    raise ValidationError("This VAT number already belongs to another supplier.")
                                supplier.tax_number = tax
                                supplier.save(update_fields=["tax_number"])
                        year = date.fromisoformat(d["date"]).year
                        marker = f"Stock OCR · {year} · {number}"
                        if StorageReceipt.objects.filter(supplier=supplier, notes=marker).exists():
                            raise ValidationError("This scanned invoice has already been received.")
                    rows = d['rows']
                    if not rows:
                        raise ValidationError('Add at least one product.')
                    if marker:
                        rows = _resolve_scanned_rows(rows, supplier)
                    for row in sorted(rows, key=lambda r: int(r['product'])):
                        p = StorageProduct.objects.get(pk=row['product'], active=True)
                        StorageReceipt.objects.create(product=p, supplier=supplier, invoice=None, opening_stock=False, notes=marker, delivery_date=d['date'], quantity=row['quantity'], units_per_package=row.get('units', 1), net_unit_price=row.get('price', 0), vat=0, discount=0)
                elif action == 'movement':
                    rows = d.get('rows', [d])
                    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
                        raise ValidationError('Add at least one product.')
                    issue_date = date.fromisoformat(d['date']) if d.get('date') else timezone.localdate()
                    for row in sorted(rows, key=lambda r: int(r['product'])):
                        StorageMovement.objects.create(
                            product=StorageProduct.objects.get(pk=row['product'], active=True),
                            employee_id=d.get('employee') or None,
                            house_id=d.get('house') or None,
                            quantity=row['quantity'], movement_type='issue',
                            movement_date=issue_date, notes=d.get('notes', ''),
                            selling_price=row.get('selling_price') if row.get('selling_price') not in ('', None) else None,
                        )
                elif action == 'selling_price':
                    m = StorageMovement.objects.select_for_update().exclude(house__customer__is_confidential=True).get(pk=d['id'], movement_type='issue')
                    v = d.get('selling_price')
                    v = None if v in (None, '') else Decimal(str(v))
                    if v is None and m.house_id and m.house.customer_id and not m.house.is_company_property:
                        if m.purchase_unit_cost is None:
                            raise ValidationError('No recorded purchase cost for this movement. Enter a selling price.')
                        v = m.purchase_unit_cost.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)
                    v = StorageMovement._meta.get_field('selling_price').clean(v, m)
                    if v != m.selling_price:
                        StorageMovement.objects.filter(pk=m.pk).update(selling_price=v)
                        # QuerySet.update bypasses model signals. Refresh the original
                        # issue month, including when a previously set price is removed.
                        if m.house_id and m.house.customer_id and not m.house.is_company_property:
                            issue_date = m.movement_date or timezone.localtime(m.created_at).date()
                            refresh_material_periods({(m.house_id, issue_date.replace(day=1))})
                else:
                    raise ValidationError('Unknown storage action.')
        except (ValidationError, IntegrityError, ValueError, TypeError, KeyError, StorageProduct.DoesNotExist, Supplier.DoesNotExist, StorageMovement.DoesNotExist, InvalidOperation) as exc:
            return Response({'detail': str(exc)}, status=400)
        return Response({'saved': True}, status=201)
