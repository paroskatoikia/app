from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from django.utils import timezone
from django.db.models import Q
from .models import StorageMovement, StorageReceipt

ZERO = Decimal('0')
def money(value):
    return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def average_purchase_cost(product_id, cutoff):
    # Weighted average of recorded purchases through the issue date.
    receipts = StorageReceipt.objects.filter(product_id=product_id, delivery_date__lte=cutoff)
    units = ZERO
    value = ZERO
    for r in receipts:
        units += r.quantity * r.units_per_package
        value += r.net_total
    return (value / units).quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP) if units else None

def customer_movements(house_ids=None, start=None, cutoff=None):
    qs = StorageMovement.objects.filter(movement_type='issue', selling_price__isnull=False, house__customer__isnull=False, house__is_company_property=False)
    if house_ids is not None:
        qs = qs.filter(house_id__in=house_ids)
    if start is not None:
        qs = qs.filter(Q(movement_date__gte=start) | Q(movement_date__isnull=True, created_at__date__gte=start))
    cutoff = cutoff or timezone.localdate()
    return qs.filter(Q(movement_date__lte=cutoff) | Q(movement_date__isnull=True, created_at__date__lte=cutoff)).select_related('house', 'product')

def material_groups(house_ids=None, start=None, cutoff=None):
    groups = defaultdict(lambda: ZERO)
    for m in customer_movements(house_ids, start, cutoff):
        groups[((m.movement_date or timezone.localtime(m.created_at).date()), m.house_id, m.house.name, m.product.category)] += money(m.quantity * m.selling_price)
    return sorted(groups.items())

def material_total(house_ids=None, start=None, cutoff=None):
    return sum((amount for _, amount in material_groups(house_ids, start, cutoff)), ZERO)
