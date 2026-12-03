"""Read-only annual financial baseline, following business overview export rules."""
from datetime import date
from decimal import Decimal
from django.utils import timezone
from django.db.models import Sum
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from .permissions import BusinessAccess
from .models import WorkEntry, Invoice, VillaProgram, Ownership, IKA, IkaGift, Company_Gas, DepartmentCost
from .services import money, get_month_dates
from .material_billing import material_total
from .business_overview_export import program_months

REVENUE = ('work_revenue', 'program_revenue', 'material_revenue')
COSTS = ('employee_cost', 'company_invoice_cost', 'fuel_cost', 'ika_cost', 'gift_cost', 'department_cost')

def totals(row):
    row['revenue'] = money(sum(row[k] for k in REVENUE))
    row['costs'] = money(sum(row[k] for k in COSTS))
    row['profit'] = money(row['revenue'] - row['costs'])
    return row

def annual_baseline(year, today=None):
    today = today or timezone.localdate()
    cutoff = min(today, date(year, 12, 31))
    programs = list(VillaProgram.objects.filter(house__is_company_property=False, house__customer__isnull=False).select_related('house'))
    program_values = {}
    for p in programs:
        for period in program_months(p, cutoff):
            if period.startswith(f'{year:04d}-'):
                program_values[period] = program_values.get(period, Decimal('0')) + money(p.price)
    rows = []
    def amount(model, field, date_field, start, end, **filters):
        return money(model.objects.filter(**{date_field+'__range': (start, end)}, **filters).aggregate(value=Sum(field))['value'])
    for month in range(1, 13):
        start, end = get_month_dates(year, month)
        row = {k: money(0) for k in REVENUE+COSTS}
        period = f'{year:04d}-{month:02d}'
        status = 'future' if start > cutoff else 'partial' if end > cutoff else 'complete'
        if status != 'future':
            end = min(end, cutoff)
            row.update(work_revenue=amount(WorkEntry,'customer_charge','work_date',start,end,ownership=Ownership.CUSTOMER),
                employee_cost=amount(WorkEntry,'employee_cost','work_date',start,end),
                program_revenue=money(program_values.get(period,0)),
                material_revenue=money(material_total(start=start,cutoff=end)),
                company_invoice_cost=amount(Invoice,'amount','invoice_date',start,end,ownership=Ownership.COMPANY),
                fuel_cost=amount(Company_Gas,'price_total','date',start,end),
                ika_cost=amount(IKA,'amount','period',start,end),
                gift_cost=amount(IkaGift,'amount','period',start,end),
                department_cost=amount(DepartmentCost,'amount','cost_date',start,end))
        rows.append(dict(totals(row), month=period, status=status))
    annual = totals({k: money(sum(r[k] for r in rows)) for k in REVENUE+COSTS})
    return {'year':year,'cutoff':cutoff.isoformat(),'complete_year':cutoff == date(year,12,31),'annual':annual,'months':rows}

class ProjectionBaselineView(APIView):
    permission_classes = [BusinessAccess]
    def get(self, request):
        today = timezone.localdate()
        try:
            year = int(request.query_params.get('year', today.year))
        except (ValueError, TypeError):
            raise ValidationError({'year':'Invalid year.'})
        if not 2000 <= year <= today.year:
            raise ValidationError({'year':'Choose a historical or current year.'})
        return Response(annual_baseline(year, today))
