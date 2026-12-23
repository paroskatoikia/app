from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from .permissions import TechnicianReadAccess
from .models import House, HouseInfo


def villas():
    return House.objects.filter(is_company_property=False, customer__isnull=False, customer__is_confidential=False).select_related('customer').order_by('customer__name', 'name', 'pk')


def fields(obj, names):
    return {name: getattr(obj, name) for name in names}


class CustomerProfileView(APIView):
    permission_classes = [TechnicianReadAccess]
    http_method_names = ['get', 'head', 'options']

    def get(self, request, pk=None):
        if pk is None:
            data = [dict(id=h.pk, customer=h.customer.name, villa=h.name, area=h.area) for h in villas()]
        else:
            h = get_object_or_404(villas(), pk=pk)
            info = HouseInfo.objects.filter(house=h).first()
            data = dict(id=h.pk, customer=h.customer.name, villa=h.name, area=h.area,
                        description=h.description,
                        info=fields(info, ('wifi_name', 'wifi_password', 'alarm_code', 'alarm_company', 'alarm_phone', 'water_meter_number', 'water_supply_number', 'electricity_meter_number', 'electricity_supply_number', 'access_instructions', 'emergency_notes')) if info else None,
                        technicians=[fields(t, ('id', 'technician_type', 'name', 'phone', 'company', 'email', 'notes', 'is_primary')) for t in info.technicians.all()] if info else [],
                        tanks=[fields(t, ('id', 'name', 'capacity_litres', 'minimum_level_litres', 'notes')) for t in h.water_tanks.order_by('name', 'pk')])
        return Response(data, headers={'Cache-Control': 'private, no-store'})
