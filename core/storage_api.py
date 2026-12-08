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

    def post(self, request):
        d = request.data
        try:
            with transaction.atomic():
                action = d.get('action')
                if action == 'product':
                    p = StorageProduct(name=d['name'].strip(), category=d['category'], unit=d['unit'])
                    p.full_clean(); p.save()
                elif action == 'receive':
                    opening = False
                    supplier = None if opening else Supplier.objects.get(pk=d['supplier'])
                    rows = d['rows']
                    if not rows:
                        raise ValidationError('Add at least one product.')
                    for row in sorted(rows, key=lambda r: int(r['product'])):
                        p = StorageProduct.objects.get(pk=row['product'], active=True)
                        StorageReceipt.objects.create(product=p, supplier=supplier, invoice=None, opening_stock=opening, delivery_date=d['date'], quantity=row['quantity'], units_per_package=row.get('units', 1), net_unit_price=row.get('price', 0), vat=0, discount=0)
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
