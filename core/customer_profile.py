from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from .permissions import TechnicianEntryAccess
from django.db import transaction
from rest_framework import serializers
from .models import Customer, House, HouseInfo, HouseTechnician, HouseWaterTank


class CustomerDetailsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = (
            'name', 'company_name', 'email', 'phone', 'address',
            'tax_number', 'notes',
        )


def villas():
    return House.objects.filter(is_company_property=False, customer__isnull=False).select_related('customer').order_by('customer__name', 'name', 'pk')


def fields(obj, names):
    return {name: getattr(obj, name) for name in names}


def completeness(h, info, technicians, tanks):
    def filled(value):
        return value is not None and bool(str(value).strip())

    def check(key, values, optional=False):
        present = sum(filled(v) for v in values)
        return dict(key=key, filled=present, total=len(values), optional=optional)

    def value(name):
        return getattr(info, name, None)

    customer = h.customer
    sections = [
        check('customer', [customer.name, customer.email, customer.phone,
                           customer.address, customer.tax_number]),
        check('villa', [h.description]),
        check('access', [value('access_instructions')]),
        check('utilities', [value('water_meter_number'), value('water_supply_number'), value('electricity_meter_number'), value('electricity_supply_number')]),
        check('technicians', [True if any(t.name and t.phone for t in technicians) else None]),
        check('wifi', [value('wifi_name'), value('wifi_password')]),
        check('alarm', [value('alarm_code'), value('alarm_company'), value('alarm_phone')]),
        check('tanks', [v for tank in tanks for v in (tank.name, tank.capacity_litres, tank.minimum_level_litres)], optional=not tanks),
    ]
    active = [s for s in sections if not s['optional']]
    done = sum(s['filled'] for s in active)
    total = sum(s['total'] for s in active)
    any_details = bool(done or technicians or tanks or filled(value('emergency_notes')))
    status = 'complete' if done == total else 'incomplete' if any_details else 'missing'
    return dict(status=status, percent=round(100 * done / total), sections=sections)


class CustomerProfileView(APIView):
    permission_classes = [TechnicianEntryAccess]
    http_method_names = ['get', 'post', 'head', 'options']

    def get(self, request, pk=None):
        if pk is None:
            houses = list(villas().prefetch_related('water_tanks'))
            infos = {i.house_id: i for i in HouseInfo.objects.filter(house_id__in=[h.pk for h in houses]).prefetch_related('technicians')}
            data = []
            for h in houses:
                info = infos.get(h.pk)
                data.append(dict(id=h.pk, customer_id=h.customer_id, customer=h.customer.name, villa=h.name, area=h.area,
                                 completeness=completeness(h, info, list(info.technicians.all()) if info else [], list(h.water_tanks.all()))))
        else:
            h = get_object_or_404(villas(), pk=pk)
            info = HouseInfo.objects.filter(house=h).first()
            data = dict(id=h.pk, customer_id=h.customer_id, customer=h.customer.name, villa=h.name, area=h.area,
                        customer_details=CustomerDetailsSerializer(h.customer).data,
                        description=h.description,
                        completeness=completeness(h, info, list(info.technicians.all()) if info else [], list(h.water_tanks.all())),
                        info=fields(info, ('wifi_name', 'wifi_password', 'alarm_code', 'alarm_company', 'alarm_phone', 'water_meter_number', 'water_supply_number', 'electricity_meter_number', 'electricity_supply_number', 'access_instructions', 'emergency_notes')) if info else None,
                        technicians=[fields(t, ('id', 'technician_type', 'name', 'phone', 'company', 'email', 'notes', 'is_primary')) for t in info.technicians.all()] if info else [],
                        tanks=[fields(t, ('id', 'name', 'capacity_litres', 'minimum_level_litres', 'notes')) for t in h.water_tanks.order_by('name', 'pk')])
        return Response(data, headers={'Cache-Control': 'private, no-store'})

    @transaction.atomic
    def post(self, request, pk=None):
        h = get_object_or_404(villas().select_for_update(of=("self",)), pk=pk)
        payload = request.data
        if 'customer_details' in payload:
            customer = Customer.objects.select_for_update().get(pk=h.customer_id)
            editor = CustomerDetailsSerializer(customer, data=payload['customer_details'], partial=True)
            editor.is_valid(raise_exception=True)
            if editor.validated_data:
                editor.save()

        def save(model, instance, data, names, **fixed):
            class Editor(serializers.ModelSerializer):
                class Meta:
                    pass
            Editor.Meta.fields = names
            Editor.Meta.model = model
            editor = Editor(instance, data=data, partial=instance is not None)
            editor.is_valid(raise_exception=True)
            return editor.save(**fixed)
        if 'description' in payload:
            save(House, h, {'description': payload['description']}, ('description',))
        info = HouseInfo.objects.filter(house=h).first()
        info = save(HouseInfo, info, payload.get('info', {}), ('wifi_name', 'wifi_password', 'alarm_code', 'alarm_company', 'alarm_phone', 'water_meter_number', 'water_supply_number', 'electricity_meter_number', 'electricity_supply_number', 'access_instructions', 'emergency_notes'), house=h)
        for item in payload.get('technicians', []):
            existing = get_object_or_404(info.technicians, pk=item['id']) if item.get('id') else None
            if item.get('_delete'):
                if existing: existing.delete()
                continue
            save(HouseTechnician, existing, item, ('technician_type', 'name', 'phone', 'company', 'email', 'notes', 'is_primary'), house_info=info)
        for item in payload.get('tanks', []):
            existing = get_object_or_404(h.water_tanks, pk=item['id']) if item.get('id') else None
            tank = save(HouseWaterTank, existing, item, ('name', 'capacity_litres', 'minimum_level_litres', 'notes'), house=h)
            if tank.minimum_level_litres > tank.capacity_litres:
                raise serializers.ValidationError('Minimum level cannot exceed tank capacity.')
        return self.get(request, pk)
