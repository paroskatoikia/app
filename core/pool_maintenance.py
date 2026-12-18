"""Generate due pool visits for an explicitly confirmed calendar week."""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .company_holidays import is_company_day_off
from .models import PoolMaintenance, PoolSchedule, VillaProgram


@transaction.atomic
def generate_weekly_pool_maintenance(*, house_ids, through_date=None):
    """Record due visits in the selected week for permitted villas only.

    Call only after an authorized user confirms the scheduled work took place.
    No billing records are created. Existing visits are left unchanged.
    """
    today = timezone.localdate()
    through_date = through_date or today
    if through_date > today:
        raise ValueError('Cannot register future pool maintenance.')
    monday = through_date - timedelta(days=through_date.weekday())
    created = 0
    existing = 0
    for offset in range(through_date.weekday() + 1):
        day = monday + timedelta(days=offset)
        if is_company_day_off(day):
            continue
        active_houses = VillaProgram.objects.filter(
            program_type='pool',
        ).filter(
            Q(start_date__isnull=True) | Q(start_date__lte=day),
            Q(end_date__isnull=True) | Q(end_date__gte=day),
        ).values('house_id')
        schedules = PoolSchedule.objects.filter(
            weekday=day.weekday(), house_id__in=house_ids,
            house__is_company_property=False, house__customer__isnull=False,
        ).filter(house_id__in=active_houses)
        for house_id in schedules.values_list('house_id', flat=True):
            _, was_created = PoolMaintenance.objects.get_or_create(
                house_id=house_id, maintenance_date=day,
            )
            if was_created:
                created += 1
            else:
                existing += 1
    return {'created': created, 'existing': existing,
            'week_start': monday.isoformat(), 'through_date': through_date.isoformat()}
