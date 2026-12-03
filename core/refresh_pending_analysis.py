from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from core.models import PendingFinancialRefresh, House, Department, VillaFinancialSummary
from core.services import PROGRAM_DEPARTMENTS, rebuild_villa_financial_summaries, rebuild_department_financial_summaries
from core.signals import _refresh_month

class Command(BaseCommand):
    help = 'Process saved financial refresh requests outside web requests.'

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('This command requires PostgreSQL for safe concurrent execution.')
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_lock(%s)', [734829101])
            locked = cursor.fetchone()[0]
        if not locked:
            raise CommandError('Another financial refresh is running.')
        try:
            rows = list(PendingFinancialRefresh.objects.values_list('pk', 'period', 'house_key'))
            if not rows:
                self.stdout.write('No pending financial changes.')
                return
            ids = [r[0] for r in rows]
            houses = {r[2] for r in rows if r[2] is not None}
            periods = {r[1] for r in rows if r[1] is not None}
            if houses:
                for house in House.objects.filter(pk__in=houses):
                    # Old months must also be cleared after a program is moved or removed.
                    periods.update(VillaFinancialSummary.objects.filter(house=house, period_type='monthly').values_list('period_start', flat=True))
                    rebuild_villa_financial_summaries(house)
                for department in Department.objects.all():
                    if department.name.strip().lower() in PROGRAM_DEPARTMENTS:
                        rebuild_department_financial_summaries(department)
            for period in sorted(periods):
                with transaction.atomic():
                    _refresh_month(period)
            # Never remove requests created while this run was processing.
            PendingFinancialRefresh.objects.filter(pk__in=ids).delete()
            self.stdout.write(self.style.SUCCESS(f'Processed {len(ids)} financial refresh requests.'))
        finally:
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_unlock(%s)', [734829101])
