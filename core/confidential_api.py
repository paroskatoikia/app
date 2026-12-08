"""Private workspace authorization. Register views in core/urls.py separately."""
import os
import hashlib
from django.core import signing
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.utils.crypto import constant_time_compare
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser, BasePermission
from rest_framework.exceptions import PermissionDenied, Throttled
from .permissions import BusinessAccess

SALT = 'core.confidential.workspace.v1'
LIFETIME = 15 * 60


def configured_hash():
    return os.environ.get('CONFIDENTIAL_PASSWORD_HASH', '').strip()


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


class ConfidentialAccess(BasePermission):
    def has_permission(self, request, view):
        if not BusinessAccess().has_permission(request, view) or not request.user.is_staff:
            return False
        password_hash = configured_hash()
        token = request.headers.get('X-Confidential-Token', '')
        if not password_hash or not token or len(token) > 4096:
            return False
        try:
            payload = signing.loads(token, salt=SALT, max_age=LIFETIME)
        except signing.BadSignature:
            return False
        return (payload.get('user') == str(request.user.pk)
                and constant_time_compare(payload.get('version', ''), fingerprint(password_hash))
                and not cache.get('confidential:revoked:' + fingerprint(token)))


class PrivateAPIView(APIView):
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'private, no-store'
        return response


class ConfidentialUnlockView(PrivateAPIView):
    permission_classes = [BusinessAccess, IsAdminUser]

    def post(self, request):
        password_hash = configured_hash()
        if not password_hash:
            raise PermissionDenied('Private access is not configured.')
        key = 'confidential:attempts:' + str(request.user.pk)
        cache.add(key, 0, timeout=300)
        try:
            attempts = cache.incr(key)
        except ValueError:
            cache.add(key, 1, timeout=300)
            attempts = 1
        if attempts > 5:
            raise Throttled(wait=300)
        password = request.data.get('password') if isinstance(request.data, dict) else None
        if not isinstance(password, str) or len(password) > 256 or not check_password(password, password_hash):
            raise PermissionDenied('Invalid password.')
        cache.delete(key)
        token = signing.dumps({'user': str(request.user.pk), 'version': fingerprint(password_hash)}, salt=SALT)
        return Response({'token': token, 'expires_in': LIFETIME})


class ConfidentialStatusView(PrivateAPIView):
    permission_classes = [ConfidentialAccess]

    def get(self, request):
        return Response({'unlocked': True})


class ConfidentialLockView(PrivateAPIView):
    permission_classes = [ConfidentialAccess]

    def post(self, request):
        token = request.headers['X-Confidential-Token']
        cache.set('confidential:revoked:' + fingerprint(token), True, timeout=LIFETIME)
        return Response({'unlocked': False})


class ConfidentialRecordsView(PrivateAPIView):
    """Explicit read-only datasets. No fallback to ordinary business endpoints."""
    permission_classes = [ConfidentialAccess]

    def get(self, request, dataset):
        from django.db.models import Q
        from rest_framework.exceptions import NotFound
        from . import models as m, serializers as s
        houses = m.House.objects.filter(customer__is_confidential=True)
        work = m.WorkEntry.objects.filter(Q(house__in=houses) | Q(special_project__house__in=houses)).distinct()
        invoices = m.Invoice.objects.filter(Q(house__in=houses) | Q(special_project__house__in=houses)).distinct()
        datasets = {
            'customers': (m.Customer.objects.filter(is_confidential=True), s.CustomerSerializer),
            'villas': (houses, s.HouseSerializer),
            'work-entries': (work, s.WorkEntrySerializer),
            'invoices': (invoices, s.InvoiceSerializer),
            'programs': (m.VillaProgram.objects.filter(house__in=houses), s.VillaProgramSerializer),
            'service-prices': (m.VillaServicePrice.objects.filter(house__in=houses), s.VillaServicePriceSerializer),
            'department-costs': (m.DepartmentCost.objects.filter(house__in=houses), s.DepartmentCostSerializer),
            'customer-payments': (m.CustomerPayment.objects.filter(customer__is_confidential=True).filter(Q(invoice__isnull=True) | Q(invoice__in=invoices)), s.CustomerPaymentSerializer),
            'supplier-payments': (m.SupplierPayment.objects.filter(invoice__in=invoices), s.SupplierPaymentSerializer),
            'special-projects': (m.SpecialProject.objects.filter(house__in=houses), s.SpecialProjectSerializer),
            'extra-checks': (m.ExtraCheck.objects.filter(house__in=houses), s.ExtraCheckSerializer),
            'house-inspections': (m.HouseInspection.objects.filter(house__in=houses), s.HouseInspectionSerializer),
            'important-job-reminders': (m.ImportantJobReminder.objects.filter(customer__is_confidential=True), s.ImportantJobReminderSerializer),
            'employees': (m.Employee.objects.filter(pk__in=work.values('employee_id')), s.EmployeeSerializer),
            'suppliers': (m.Supplier.objects.filter(pk__in=invoices.values('supplier_id')), s.SupplierSerializer),
            'departments': (m.Department.objects.all(), s.DepartmentSerializer),
            'services': (m.ServiceCategory.objects.all(), s.ServiceCategorySerializer),
        }
        if dataset not in datasets:
            raise NotFound('Private dataset is not available.')
        queryset, serializer = datasets[dataset]
        return Response(serializer(queryset, many=True, context={'request': request}).data)


class ConfidentialStatementView(PrivateAPIView):
    permission_classes = [ConfidentialAccess]

    def get(self, request, customer_id, output_format):
        import re
        from django.shortcuts import get_object_or_404
        from django.core.exceptions import ValidationError
        from rest_framework.exceptions import ValidationError as APIValidationError
        from .models import Customer
        from .customer_statement_export import export_customer_statement
        customer = get_object_or_404(Customer, pk=customer_id, is_confidential=True)
        month = request.query_params.get('month', '')
        if not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', month):
            raise APIValidationError('Select a valid billing month.')
        if output_format not in ('pdf', 'zip', 'excel'):
            raise APIValidationError('Invalid statement format.')
        try:
            return export_customer_statement(customer, month=month, output_format=output_format)
        except ValidationError as exc:
            raise APIValidationError(exc.messages)
