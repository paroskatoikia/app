from datetime import date, timedelta
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from ...models import House
from ...pool_maintenance import generate_weekly_pool_maintenance


class Command(BaseCommand):
    help = 'Record assumed completed recurring pool visits through the selected date.'

    def add_arguments(self, parser):
        parser.add_argument('--through-date', type=date.fromisoformat)

    def handle(self, *args, **options):
        today = timezone.localdate()
        through = options['through_date'] or today - timedelta(days=1)
        if through > today:
            raise CommandError('Cannot register future visits.')
        houses = House.objects.filter(is_company_property=False, customer__isnull=False)
        result = generate_weekly_pool_maintenance(house_ids=houses.values_list('pk', flat=True), through_date=through)
        self.stdout.write(self.style.SUCCESS(str(result)))
