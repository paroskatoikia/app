from decimal import Decimal
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.db.models import Q
from django.utils import timezone
from .models import WorkEntry, Invoice, Company_Gas, DepartmentCost, StorageMovement, StorageReceipt, HouseInspection
from .services import money, extra_check_total
from .material_billing import customer_movements, material_total


def daily_report(day):
    def destination(h):
        return {'customer': str(h.customer) if h and h.customer_id and not h.is_company_property else 'Εταιρεία', 'villa': h.name if h else '—'}
    work = []
    for w in WorkEntry.objects.filter(work_date=day).select_related('house__customer','employee','service__department','special_project','extra_check').order_by('house__customer__name','house__name','service__department__name','pk'):
        work.append(dict(destination(w.house), employee=str(w.employee), employee_id=w.employee_id, department=str(w.service.department), service=str(w.service), special_project_id=w.special_project_id, project_title=w.special_project.title if w.special_project_id else '', project_description=w.special_project.description if w.special_project_id else '', extra_check_id=w.extra_check_id, extra_check_title=w.extra_check.title if w.extra_check_id else '', extra_check_description=w.extra_check.description if w.extra_check_id else '', description=w.description, hours=w.hours, revenue=w.customer_charge if w.ownership=='customer' else Decimal(0), cost=w.employee_cost, additional_notes=w.additional_charges_notes))
    # Use the selected calendar day in Greece, not the server's UTC date.
    athens = ZoneInfo("Europe/Athens")
    start = datetime.combine(day, time.min, tzinfo=athens)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=athens)
    house_checks = []
    for check in HouseInspection.objects.filter(
        inspection_date__gte=start, inspection_date__lt=end
    ).select_related('house__customer').order_by('inspection_date', 'pk'):
        house_checks.append(dict(
            destination(check.house), id=check.pk,
            inspection_date=timezone.localtime(check.inspection_date, athens).isoformat(),
            checked_by=check.checked_by, condition=check.condition,
            condition_display=check.get_condition_display(), notes=check.notes,
        ))
    house_check_summary = dict(total=len(house_checks))
    for condition, _ in HouseInspection.CONDITION_CHOICES:
        house_check_summary[condition] = sum(c['condition'] == condition for c in house_checks)
    invoices=[]
    for i in Invoice.objects.filter(invoice_date=day).select_related('house__customer','supplier','department').order_by('ownership','pk'):
        invoices.append(dict(destination(i.house), number=i.invoice_number, supplier=str(i.supplier), department=str(i.department), description=i.description, amount=i.amount, ownership=i.ownership, stock=StorageReceipt.objects.filter(invoice=i).exists()))
    gas=[dict(employee=str(g.employee), department=str(g.employee.department), kind=g.get_gas_type_display(), amount=g.price_total, notes=g.notes) for g in Company_Gas.objects.filter(date=day).select_related('employee__department')]
    other=[dict(destination(c.house), department=str(c.department), description=c.description, notes=c.notes, amount=c.amount) for c in DepartmentCost.objects.filter(cost_date=day).select_related('house__customer','department')]
    moves=[]
    for m in StorageMovement.objects.filter(Q(movement_date=day)|Q(movement_date__isnull=True,created_at__date=day)).select_related('house__customer','product','employee'):
        moves.append(dict(destination(m.house), product=m.product.name, unit=m.product.get_unit_display(), employee=str(m.employee) if m.employee else '—', kind=m.movement_type, quantity=m.quantity, cost=money(m.quantity*m.purchase_unit_cost) if m.purchase_unit_cost is not None else None, revenue=money(m.quantity*m.selling_price) if m.movement_type=='issue' and m.selling_price is not None and m.house and m.house.customer_id and not m.house.is_company_property else None, notes=m.notes))
    receipts=[dict(product=r.product.name, quantity=r.quantity*r.units_per_package, unit=r.product.get_unit_display(), supplier=str(r.supplier) if r.supplier else '—', invoice=r.invoice.invoice_number if r.invoice else '—', amount=r.net_total, notes=r.notes) for r in StorageReceipt.objects.filter(delivery_date=day).select_related('product','supplier','invoice')]
    def total(rows,key): return money(sum((r[key] or Decimal(0) for r in rows),Decimal(0)))
    extra_revenue=extra_check_total(start=day,end=day); revenue=money(total(work,'revenue')+extra_revenue); wages=total(work,'cost'); material=material_total(None,day,day)
    issued=[m for m in moves if m['kind']=='issue']; material_cost=total(issued,'cost')
    company=[i for i in invoices if i['ownership']=='company']; nonstock=total([i for i in company if not i['stock']],'amount')
    fuel=total(gas,'amount'); expenses=total(other,'amount'); gross=money(revenue+material-wages-material_cost)
    return dict(day=day.isoformat(),work=work,house_checks=house_checks,house_check_summary=house_check_summary,invoices=invoices,gas=gas,other=other,moves=moves,receipts=receipts,summary=dict(revenue=revenue,extra_check_revenue=extra_revenue,wages=wages,material=material,material_cost=material_cost,fuel=fuel,other=expenses,company_invoices=total(company,'amount'),stock_invoices=total([i for i in company if i['stock']],'amount'),nonstock=nonstock,customer_invoices=total([i for i in invoices if i['ownership']=='customer'],'amount'),gross=gross,result=money(gross-fuel-expenses-nonstock),unknown_cost=sum(m['cost'] is None for m in issued)))
