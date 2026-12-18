from django.shortcuts import render
from django.db import transaction
from django.core.exceptions import ValidationError as ModelValidationError
from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import ValidationError as APIValidationError

# Create your views here.
from rest_framework import viewsets, mixins
from .permissions import BusinessAccess, TechnicianReadAccess, TechnicianEntryAccess, is_technician
from rest_framework.decorators import action
from rest_framework.parsers import JSONParser, FormParser, MultiPartParser


from .models import (
    Customer,
    House,
    VillaProgram,
    Department,
    ServiceCategory,
    VillaServicePrice,
    Employee,
    EmployeeGroup,
    WorkEntry,
    Invoice,
    DepartmentCost,
    VillaFinancialSummary,
    DepartmentFinancialSummary,
)

from .serializers import (
    CustomerSerializer,
    HouseSerializer,
    VillaProgramSerializer,
    DepartmentSerializer,
    ServiceCategorySerializer,
    VillaServicePriceSerializer,
    EmployeeSerializer,
    EmployeeGroupSerializer,
    WorkEntrySerializer,
    InvoiceSerializer,
    DepartmentCostSerializer,
    VillaFinancialSummarySerializer,
    DepartmentFinancialSummarySerializer,
)


class ConfidentialListMixin:
    """Default operational scope; confidential records are not listed or retrieved."""
    confidential_paths = ()

    def get_queryset(self):
        queryset = super().get_queryset()
        for path in self.confidential_paths:
            queryset = queryset.exclude(**{path: True})
        return queryset


class BaseModelViewSet(ConfidentialListMixin, viewsets.ModelViewSet):
    permission_classes = [BusinessAccess]

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    def perform_update(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise APIValidationError("This record is linked to other records and cannot be deleted.")


class CustomerViewSet(BaseModelViewSet):
    confidential_paths = ('is_confidential',)
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
    search_fields = ["name", "company_name", "email", "phone"]
    ordering_fields = ["name", "created_at"]

    @action(detail=False, methods=["post"], url_path="exact-name")
    def exact_name(self, request):
        """Operational discovery only; never unlocks financial endpoints."""
        import unicodedata
        from rest_framework.response import Response

        def normalize(value):
            value = unicodedata.normalize("NFD", value.casefold())
            return " ".join("".join(c for c in value if not unicodedata.category(c).startswith("M")).split())

        name = request.data.get("name") if isinstance(request.data, dict) else None
        if not isinstance(name, str) or len(name) > 500:
            raise APIValidationError({"name": "Enter the complete customer or villa name."})
        target = normalize(name)
        customer_ids = set()
        villa_ids = set()
        partial = request.data.get("language") == "en" and not is_technician(request.user)
        def matches(registered):
            value = normalize(registered or "")
            return all(term in value for term in target.split()) if partial else value == target
        if target or partial:
            customer_ids = {pk for pk, registered in Customer.objects.values_list("pk", "name").iterator()
                            if matches(registered)}
            villa_ids = {pk for pk, registered in House.objects.filter(customer__isnull=False).values_list("pk", "name").iterator()
                         if matches(registered)}
        from django.db.models import Q
        houses = House.objects.filter(Q(customer_id__in=customer_ids) | Q(pk__in=villa_ids)).select_related("customer").order_by("name", "pk")
        customer_ids.update(houses.values_list("customer_id", flat=True))
        customers = Customer.objects.filter(pk__in=customer_ids).order_by("name", "pk")
        # Return only selection metadata, not balances, statements or contact details.
        response = Response({
            "customers": list(customers.values("id", "name")),
            "villas": list(houses.values("id", "name", "customer_id")),
        })
        response["Cache-Control"] = "private, no-store"
        return response


    @action(detail=False, methods=["get"], url_path="shared-allocations", permission_classes=[BusinessAccess])
    def shared_allocations(self, request):
        if is_technician(request.user):
            raise PermissionDenied("Shared financial allocations are available to business staff only.")
        qs = shared_villa_allocations(end=timezone.localdate()).filter(
            customer_id__in=self.get_queryset().values("pk")
        ).select_related(
            "house", "customer", "charge__department", "charge__invoice__supplier",
        ).order_by("-charge__charge_date", "-pk")
        customer_id = request.query_params.get("customer")
        if customer_id is not None:
            try:
                customer_id = int(customer_id)
            except (TypeError, ValueError):
                raise APIValidationError({"customer": "Enter a valid customer ID."})
            qs = qs.filter(customer_id=customer_id)
        page = self.paginate_queryset(qs)
        data = VillaSharedAllocationSerializer(page if page is not None else qs, many=True).data
        response = self.get_paginated_response(data) if page is not None else Response(data)
        response["Cache-Control"] = "private, no-store"
        return response

    @action(
        detail=True,
        methods=["get"],
        url_path="export-statement",
    )
    def export_statement(self, request, pk=None):
        from django.core.exceptions import ValidationError
        from rest_framework.exceptions import ValidationError as APIValidationError
        from .customer_statement_export import export_customer_statement

        customer = self.get_object()
        month = request.query_params.get("month")

        try:
            output_format = request.query_params.get("output", "zip")
            if output_format not in ("zip", "pdf", "excel"):
                raise APIValidationError("Output must be zip, pdf or excel.")
            return export_customer_statement(customer, month=month, output_format=output_format)
        except ValidationError as exc:
            raise APIValidationError(exc.messages)


    def _download_statement_format(self, request, output_format):
        from django.core.exceptions import ValidationError
        from rest_framework.exceptions import ValidationError as APIValidationError
        from .customer_statement_export import export_customer_statement
        try:
            return export_customer_statement(self.get_object(), month=request.query_params.get("month"), output_format=output_format)
        except ValidationError as exc:
            raise APIValidationError(exc.messages)

    @action(detail=True, methods=["get"], url_path="statement-pdf")
    def statement_pdf(self, request, pk=None):
        return self._download_statement_format(request, "pdf")

    @action(detail=True, methods=["get"], url_path="statement-excel")
    def statement_excel(self, request, pk=None):
        return self._download_statement_format(request, "excel")


# Shared-expense selection, preview and atomic posting.
from decimal import Decimal
import unicodedata
import json
import logging
from django.db import IntegrityError
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied
from .models import VillaGroup
from .serializers import (
    VillaGroupSelectionInputSerializer, VillaSharedAllocationInputSerializer,
    VillaSharedWorkInputSerializer, VillaSharedInvoiceInputSerializer,
    VillaSharedChargeSerializer, VillaSharedAllocationSerializer,
)
from .services import calculate_shared_villa_distribution, post_villa_shared_charge, shared_villa_allocations


def _villa_group_normalize_name(value):
    decomposed = unicodedata.normalize("NFD", (value or "").casefold())
    return " ".join(
        "".join(c for c in decomposed if not unicodedata.category(c).startswith("M")).split()
    )


def _villa_group_anchor(request, data):
    if is_technician(request.user):
        raise PermissionDenied("Villa groups are available to business staff only.")
    anchor = House.objects.filter(
        pk=data["house"], customer__isnull=False, is_company_property=False
    ).select_related("customer").first()
    english = data.get("language") == "en"
    if anchor and anchor.customer.is_confidential and not english:
        entered = _villa_group_normalize_name(data.get("name", ""))
        if not entered or entered not in (
            _villa_group_normalize_name(anchor.name),
            _villa_group_normalize_name(anchor.customer.name),
        ):
            anchor = None
    if anchor is None:
        raise APIValidationError({"house": "Select an accessible customer villa."})
    return anchor, english


def _villa_group_candidates(anchor):
    return VillaGroup.objects.filter(is_active=True).filter(
        Q(members__house_id=anchor.pk)
        | Q(plot_links__plot_group__members__house_id=anchor.pk)
    ).distinct().order_by("kind", "name", "pk")


def _villa_group_houses(group):
    return list(group.get_houses().select_related("customer"))


def _villa_group_accessible(houses, anchor, english):
    # Do not silently drop confidential group participants: that alters the split.
    # In Greek mode only the exact-name-selected confidential anchor is visible.
    return all(
        house.customer_id and not house.is_company_property
        and (english or house.pk == anchor.pk or not house.customer.is_confidential)
        for house in houses
    )


def _villa_group_display_house(house, weight=None):
    return {
        "id": house.pk,
        "name": house.name,
        "customer_id": house.customer_id,
        "customer_name": house.customer.name,
        "effective_share": None if weight is None else format(weight * Decimal("1000"), "f"),
    }


def _villa_group_weights(group, houses):
    weights = group.get_ownership_weights()
    if set(weights) != {house.pk for house in houses}:
        raise ModelValidationError("Group membership changed. Refresh and try again.")
    return weights


def _resolve_villa_group_selection(request, data, *, lock=False):
    anchor, english = _villa_group_anchor(request, data)
    query = VillaGroup.objects.filter(pk=data["group"], is_active=True)
    if lock:
        query = query.select_for_update()
    group = query.first()
    if group is None:
        raise APIValidationError({"group": "Select an active group containing the chosen villa."})
    if lock:
        list(VillaGroup.objects.select_for_update().filter(
            pk__in=group.plot_links.values_list("plot_group_id", flat=True)
        ).order_by("pk"))
    houses = _villa_group_houses(group)
    group_ids = {house.pk for house in houses}
    if anchor.pk not in group_ids:
        raise APIValidationError({"group": "Select an active group containing the chosen villa."})
    if not _villa_group_accessible(houses, anchor, english):
        raise APIValidationError({"group": "The complete group is not available in this mode. Check its members or switch to English."})
    selected_ids = set(data.get("house_ids", group_ids))
    if not selected_ids or len(selected_ids) > 500:
        raise APIValidationError({"house_ids": "Select between 1 and 500 villas."})
    selected_query = House.objects.filter(pk__in=selected_ids).select_related("customer").order_by("name", "pk")
    if lock:
        selected_query = selected_query.select_for_update(of=("self",))
    selected = list(selected_query)
    if len(selected) != len(selected_ids) or not _villa_group_accessible(selected, anchor, english):
        raise APIValidationError({"house_ids": "Select accessible customer villas only."})
    try:
        split = calculate_shared_villa_distribution(
            group, sorted(selected_ids), data["amount"],
            method=data["method"], excluded_policy=data.get("excluded_policy", ""),
            custom_shares=data.get("custom_shares"),
        )
    except ModelValidationError as exc:
        raise APIValidationError({"allocation": exc.messages}) from exc
    return group, houses, selected, split


def _post_selected_villa_charge(group, selected, data, **sources):
    return post_villa_shared_charge(
        group=group, house_ids=[house.pk for house in selected], amount=data["amount"],
        method=data["method"], excluded_policy=data.get("excluded_policy", ""),
        custom_shares=data.get("custom_shares"), **sources
    )


def _require_shared_add_permission(request, model_name):
    if is_technician(request.user) or not request.user.has_perm(f"core.add_{model_name}"):
        raise PermissionDenied("You do not have permission to post this shared charge.")


def _shared_invoice_input(request):
    data = request.data
    if not hasattr(data, "get"):
        raise APIValidationError("Submit an invoice and its allocation.")
    allocation = data.get("allocation")
    if isinstance(allocation, str):
        try:
            allocation = json.loads(allocation)
        except (ValueError, TypeError) as exc:
            raise APIValidationError({"allocation": "Invalid allocation JSON."}) from exc
    if not isinstance(allocation, dict):
        raise APIValidationError({"allocation": "Submit a shared allocation object."})
    invoice = data.get("invoice")
    if invoice is None:
        invoice = {key: data.get(key) for key in (
            "supplier", "invoice_number", "invoice_date", "amount", "department", "description", "attachment"
        ) if key in data}
    elif isinstance(invoice, str):
        try:
            invoice = json.loads(invoice)
        except (ValueError, TypeError) as exc:
            raise APIValidationError({"invoice": "Invalid invoice JSON."}) from exc
    if not isinstance(invoice, dict):
        raise APIValidationError({"invoice": "Submit original supplier invoice fields."})
    if "attachment" in request.FILES:
        invoice = {**invoice, "attachment": request.FILES["attachment"]}
    if data.get("special_project") or data.get("company_fuel"):
        raise APIValidationError("Construction and fuel invoices cannot use shared villa allocation.")
    return {"allocation": allocation, "invoice": invoice}


def _cleanup_failed_shared_invoice_attachment(invoice):
    # A DB rollback does not roll back file storage. Remove only the new source.
    if invoice is None or not invoice.attachment or not invoice.attachment.name:
        return
    try:
        if not Invoice.objects.filter(pk=invoice.pk, attachment=invoice.attachment.name).exists():
            invoice.attachment.storage.delete(invoice.attachment.name)
    except Exception:
        logging.getLogger(__name__).exception("Could not clean up attachment for failed shared invoice.")


def _villa_group_response(payload):
    response = Response(payload)
    response["Cache-Control"] = "private, no-store"
    return response


class HouseViewSet(BaseModelViewSet):
    confidential_paths = ('customer__is_confidential',)
    queryset = House.objects.select_related("customer").all()
    serializer_class = HouseSerializer
    search_fields = ["name", "area", "customer__name"]
    filterset_fields = ["customer", "is_company_property"]
    ordering_fields = ["name", "created_at"]

    @action(detail=False, methods=["post"], url_path="group-directory", permission_classes=[BusinessAccess])
    def group_directory(self, request):
        """Discover active complexes and plots without a preselected villa.

        A directory entry includes a server-chosen anchor for the existing
        group-preview/posting contract. It never silently removes confidential
        owners or permits a Greek-mode exact-name lookup without the name.
        """
        if is_technician(request.user):
            raise PermissionDenied("Villa groups are available to business staff only.")
        if not hasattr(request.data, "get"):
            raise APIValidationError("Submit a language selection.")
        english = request.data.get("language") == "en"
        groups = []
        unavailable = False
        for group in VillaGroup.objects.filter(is_active=True).prefetch_related("plot_links").order_by("name", "pk"):
            houses = _villa_group_houses(group)
            if not houses:
                continue
            # A directory is not an exact-name search: in Greek mode even the
            # internally chosen anchor must be non-confidential.
            if any(not h.customer_id or h.is_company_property or
                   (not english and h.customer.is_confidential) for h in houses):
                unavailable = True
                continue
            anchor = houses[0]
            groups.append({
                "id": group.pk,
                "name": group.name,
                "kind": group.kind,
                "villa_count": len(houses),
                "anchor": {"id": anchor.pk, "name": anchor.name},
                "plot_ids": [link.plot_group_id for link in group.plot_links.all()]
                if group.kind == VillaGroup.Kind.COMPLEX else [],
            })
        visible_ids = {row["id"] for row in groups}
        for row in groups:
            row["plot_ids"] = [pk for pk in row["plot_ids"] if pk in visible_ids]
        return _villa_group_response({"groups": groups, "unavailable_groups": unavailable})

    @action(detail=False, methods=["post"], url_path="group-options", permission_classes=[BusinessAccess])
    def group_options(self, request):
        """Suggest plots, complexes and custom groups containing the selected villa."""
        serializer = VillaGroupSelectionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        anchor, english = _villa_group_anchor(request, serializer.validated_data)
        groups = []
        unavailable = False
        for group in _villa_group_candidates(anchor):
            houses = _villa_group_houses(group)
            if not _villa_group_accessible(houses, anchor, english):
                unavailable = True
                continue
            try:
                weights = _villa_group_weights(group, houses)
                error = None
            except ModelValidationError as exc:
                weights = {}
                error = "; ".join(exc.messages)
            groups.append({
                "id": group.pk,
                "name": group.name,
                "kind": group.kind,
                "allocation_method": group.allocation_method,
                "ownership_ready": error is None,
                "ownership_error": error,
                "villas": [
                    _villa_group_display_house(house, weights.get(house.pk)) for house in houses
                ],
            })
        return _villa_group_response({
            "house": anchor.pk,
            "groups": groups,
            "unavailable_groups": unavailable,
        })

    @action(detail=False, methods=["post"], url_path="group-preview", permission_classes=[BusinessAccess])
    def group_preview(self, request):
        """Calculate a non-posting charge preview, with explicit handling of excluded villas."""
        serializer = VillaSharedAllocationInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        group, group_houses, selected, split = _resolve_villa_group_selection(request, data)
        allocations, unallocated = split["amounts"], split["unallocated"]
        weights = split["weights"] if data["method"] == "ownership" else {}
        allocated = sum(allocations.values(), Decimal("0.00"))
        return _villa_group_response({
            "group": group.pk, "group_name": group.name, "method": data["method"],
            "excluded_policy": data.get("excluded_policy"),
            "amount": format(data["amount"], ".2f"),
            "allocated_amount": format(allocated, ".2f"),
            "unallocated_amount": format(unallocated, ".2f"),
            "excluded_count": len({house.pk for house in group_houses} - {house.pk for house in selected}),
            "allocations": [
                {**_villa_group_display_house(house, weights.get(house.pk)),
                 "amount": format(allocations[house.pk], ".2f")}
                for house in selected
            ],
            "preview_only": True,
        })


class VillaProgramViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = VillaProgram.objects.select_related("house").all()
    serializer_class = VillaProgramSerializer
    filterset_fields = ["house", "program_type"]
    ordering_fields = ["program_type", "price", "start_date", "end_date"]


class DepartmentViewSet(BaseModelViewSet):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    search_fields = ["name", "description"]
    ordering_fields = ["name"]


class ServiceCategoryViewSet(BaseModelViewSet):
    queryset = ServiceCategory.objects.select_related("department").all()
    serializer_class = ServiceCategorySerializer
    filterset_fields = ["department"]
    search_fields = ["name", "department__name"]
    ordering_fields = ["name"]


class VillaServicePriceViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = VillaServicePrice.objects.select_related(
        "house",
        "service",
        "service__department",
    ).all()
    serializer_class = VillaServicePriceSerializer
    filterset_fields = ["house", "service"]
    ordering_fields = ["hourly_price"]


class EmployeeGroupViewSet(viewsets.ReadOnlyModelViewSet):
    """Active employee selection templates; managed exclusively in Django Admin."""
    permission_classes = [BusinessAccess]
    queryset = EmployeeGroup.objects.filter(is_active=True).prefetch_related("employees")
    serializer_class = EmployeeGroupSerializer
    search_fields = ["name"]
    ordering_fields = ["name"]


class EmployeeViewSet(BaseModelViewSet):
    queryset = Employee.objects.select_related("department").all()
    serializer_class = EmployeeSerializer
    filterset_fields = ["department", "salary_type", "is_active"]
    search_fields = ["first_name", "last_name", "email", "phone"]
    ordering_fields = ["first_name", "last_name", "hire_date"]


    @action(detail=False, methods=['get', 'post'], url_path='attendance', permission_classes=[BusinessAccess])
    def attendance(self, request):
        from datetime import date
        from django.db.models import Sum
        from .models import EmployeeAttendance
        from .serializers import EmployeeAttendanceSerializer
        payload = request.query_params if request.method == 'GET' else request.data
        if not hasattr(payload, 'get'):
            raise APIValidationError('Expected an object.')
        try:
            day = date.fromisoformat(payload.get('date', ''))
        except (ValueError, TypeError):
            raise APIValidationError({'date': 'Enter a valid date (YYYY-MM-DD).'})
        if request.method == 'POST':
            rows = payload.get('entries')
            if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
                raise APIValidationError('Submit between 1 and 500 attendance entries.')
            seen = set()
            with transaction.atomic():
                for row in rows:
                    if not isinstance(row, dict):
                        raise APIValidationError('Invalid attendance entry.')
                    try:
                        employee_id = int(row.get('employee'))
                    except (ValueError, TypeError):
                        raise APIValidationError('Invalid employee.')
                    if employee_id in seen:
                        raise APIValidationError('Duplicate employee in submission.')
                    seen.add(employee_id)
                employees = {e.pk: e for e in Employee.objects.select_for_update().filter(pk__in=seen).order_by('pk')}
                for row in rows:
                    employee_id = int(row['employee'])
                    employee = employees.get(employee_id)
                    existing = EmployeeAttendance.objects.filter(employee_id=employee_id, date=day).first()
                    if employee is None or (not employee.is_active and existing is None):
                        raise APIValidationError({'employee': f'Employee {employee_id} is unavailable.'})
                    data = {k: row[k] for k in ('status', 'hours', 'notes') if k in row}
                    data.update(employee=employee_id, date=day.isoformat())
                    serializer = EmployeeAttendanceSerializer(existing, data=data, context=self.get_serializer_context())
                    serializer.is_valid(raise_exception=True)
                    serializer.save()
        records = {r.employee_id: r for r in EmployeeAttendance.objects.filter(date=day).select_related('employee')}
        from django.db.models import Q
        employees = Employee.objects.filter(Q(is_active=True) | Q(pk__in=records)).order_by('last_name', 'first_name', 'pk')
        totals = dict(WorkEntry.objects.filter(work_date=day).values('employee_id').annotate(total=Sum('hours')).values_list('employee_id', 'total'))
        return Response({'date': day.isoformat(), 'entries': [
            {'employee': e.pk, 'employee_name': str(e), 'salary_type': records[e.pk].salary_type if e.pk in records else e.salary_type,
             'suggested_hours': str(totals.get(e.pk, 0)),
             'attendance': EmployeeAttendanceSerializer(records[e.pk]).data if e.pk in records else None}
            for e in employees if e.pk in records or not e.hire_date or e.hire_date <= day
        ]})

    @action(detail=False, methods=['get'], url_path='attendance-month', permission_classes=[BusinessAccess])
    def attendance_month(self, request):
        from datetime import date
        from calendar import monthrange
        from .models import EmployeeAttendance
        from .serializers import EmployeeAttendanceSerializer
        try:
            start = date.fromisoformat(request.query_params.get('month', '') + '-01')
            end = start.replace(day=monthrange(start.year, start.month)[1])
        except (ValueError, TypeError):
            raise APIValidationError({'month': 'Enter a valid month (YYYY-MM).'})
        records = EmployeeAttendance.objects.filter(date__range=(start, end)).select_related('employee')
        return Response({'month': start.strftime('%Y-%m'), 'days': end.day,
                         'entries': EmployeeAttendanceSerializer(records, many=True).data})

from rest_framework.response import Response
from rest_framework import status


class WorkEntryViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential', 'special_project__house__customer__is_confidential', 'extra_check__house__customer__is_confidential',
                          'shared_villa_source__charge__allocations__customer__is_confidential')

    @action(detail=False, methods=["post"], url_path="group-charge", permission_classes=[BusinessAccess])
    def group_charge(self, request):
        return self._create_shared_work(request, request.data)

    def _create_shared_work(self, request, incoming):
        _require_shared_add_permission(request, "workentry")
        serializer = VillaSharedWorkInputSerializer(data=incoming, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        allocation = data["allocation"]
        from .signals import batch_financial_refresh
        try:
            with transaction.atomic(), batch_financial_refresh():
                group, _, selected, _ = _resolve_villa_group_selection(request, allocation, lock=True)
                entries = []
                for row in data["entries"]:
                    entries.append(WorkEntry.objects.create(
                        employee=row["employee"], service=row["service"],
                        work_date=row["work_date"], hours=row["hours"],
                        description=row.get("description") or data.get("description", ""),
                        ownership="company", house=None, additional_charges=Decimal("0.00"),
                    ))
                charge = _post_selected_villa_charge(
                    group, selected, allocation, work_entries=entries, description=data.get("description", "")
                )
                source_rows = self.queryset.filter(pk__in=[entry.pk for entry in entries]).order_by("pk")
                payload = {"charge": VillaSharedChargeSerializer(charge).data,
                           "entries": self.get_serializer(source_rows, many=True).data}
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages)) from exc
        except IntegrityError as exc:
            raise APIValidationError("Shared work could not be saved. No partial charges were posted.") from exc
        response = _villa_group_response(payload)
        response.status_code = 201
        return response

    @action(detail=False, methods=["get"], url_path="daily-report", permission_classes=[BusinessAccess])
    def daily_report(self, request):
        from datetime import date
        from django.utils import timezone
        from rest_framework.response import Response
        from .daily_report import daily_report
        try:
            day = date.fromisoformat(request.query_params.get("date", timezone.localdate().isoformat()))
        except ValueError:
            raise APIValidationError("Invalid report date.")
        if day > timezone.localdate():
            raise APIValidationError("Report date cannot be in the future.")
        return Response(daily_report(day))

    @action(detail=False, methods=["post"], url_path="extra-check")
    def create_extra_check(self, request):
        return self._create_extra_check(request.data)

    def _create_extra_check(self, incoming):
        """Create one flat-fee check and all its employee entries atomically."""
        from .signals import batch_financial_refresh
        if not isinstance(incoming, dict):
            raise APIValidationError("Submit a check and its work entries.")
        check_data = incoming.get("check")
        entries = incoming.get("entries")
        if not isinstance(check_data, dict) or not isinstance(entries, list) or not 1 <= len(entries) <= 50:
            raise APIValidationError("Submit a check and between 1 and 50 work entries.")
        if any(not isinstance(row, dict) for row in entries):
            raise APIValidationError("Invalid work entry.")
        check_serializer = ExtraCheckSerializer(data=check_data, context=self.get_serializer_context())
        check_serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic(), batch_financial_refresh():
                check = check_serializer.save()
                rows = []
                for row in entries:
                    data = dict(row)
                    data.pop("service", None)
                    data.update(extra_check=check.pk, special_project=None, house=check.house_id,
                                work_date=check.check_date.isoformat(), ownership="customer", additional_charges="0.00")
                    rows.append(data)
                serializer = self.get_serializer(data=rows, many=True)
                serializer.is_valid(raise_exception=True)
                employees = [row["employee"].pk for row in serializer.validated_data]
                if len(employees) != len(set(employees)):
                    raise APIValidationError("Each employee may appear only once per check submission.")
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response({"check": check_serializer.data, "entries": serializer.data}, status=201)

    def _create_batch(self, request, incoming=None):
        from .signals import batch_financial_refresh
        from rest_framework import serializers
        from decimal import Decimal
        incoming = request.data if incoming is None else incoming
        if isinstance(incoming, dict) and "allocation" in incoming:
            return self._create_shared_work(request, incoming)
        group_fee = None
        if isinstance(incoming, dict):
            class GroupInput(serializers.Serializer):
                entries = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=50)
                special_fee = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0"))
            payload = GroupInput(data=incoming)
            payload.is_valid(raise_exception=True)
            incoming = payload.validated_data["entries"]
            group_fee = payload.validated_data["special_fee"]
        if not isinstance(incoming, list) or not 1 <= len(incoming) <= 50 or any(not isinstance(row, dict) for row in incoming):
            raise APIValidationError("Submit between 1 and 50 work entries.")
        if group_fee is not None:
            incoming = [dict(row, is_special=True, special_fee="0.00") for row in incoming]
        serializer = self.get_serializer(data=incoming, many=True)
        serializer.is_valid(raise_exception=True)
        rows = serializer.validated_data
        if group_fee is not None:
            first = rows[0]
            if any(any(row.get(key) != first.get(key) for key in ("house", "service", "work_date", "ownership")) for row in rows):
                raise APIValidationError("A flat-fee group must share the same villa, service and work date.")
            employees = [row["employee"].pk for row in rows]
            if len(set(employees)) != len(employees):
                raise APIValidationError("Each employee may appear only once per flat-fee job.")
            weights = [row.get("hours", Decimal("0")) for row in rows]
            if not sum(weights):
                weights = [Decimal(1)] * len(rows)
            cents = int(group_fee * 100)
            total_weight = sum(weights)
            exact = [Decimal(cents) * weight / total_weight for weight in weights]
            shares = [int(value) for value in exact]
            order = sorted(range(len(rows)), key=lambda i: exact[i] - shares[i], reverse=True)
            for i in order[:cents - sum(shares)]:
                shares[i] += 1
            for row, share in zip(rows, shares):
                row["special_fee"] = Decimal(share) / 100
        elif len(rows) > 1 and any(row.get("is_special") for row in rows):
            raise APIValidationError("Submit one group special_fee with entries for a flat-fee group.")
        try:
            with transaction.atomic(), batch_financial_refresh():
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response(serializer.data, status=201)

    @action(detail=False, methods=["post"], url_path="multi-job")
    def multi_job(self, request):
        """Save several independent jobs, each with its own pricing, together."""
        from .signals import batch_financial_refresh
        jobs = request.data.get("jobs") if isinstance(request.data, dict) else None
        if not isinstance(jobs, list) or not 1 <= len(jobs) <= 50:
            raise APIValidationError("Submit between 1 and 50 jobs.")
        count = 0
        for job in jobs:
            if not isinstance(job, dict) or job.get("kind") not in ("work", "extra", "shared"):
                raise APIValidationError("Invalid job type.")
            payload = job.get("payload")
            rows = payload.get("entries") if isinstance(payload, dict) else payload
            if not isinstance(rows, list) or not 1 <= len(rows) <= 50:
                raise APIValidationError("Each job needs between 1 and 50 employee entries.")
            count += len(rows)
        if count > 500:
            raise APIValidationError("Maximum 500 employee entries per submission.")
        results = []
        with transaction.atomic(), batch_financial_refresh():
            for index, job in enumerate(jobs):
                try:
                    if job["kind"] == "extra":
                        result = self._create_extra_check(job["payload"])
                    elif job["kind"] == "shared":
                        result = self._create_shared_work(request, job["payload"])
                    else:
                        result = self._create_batch(request, job["payload"])
                    results.append(result.data)
                except APIValidationError as exc:
                    raise APIValidationError({"job": index + 1, "errors": exc.detail}) from exc
        return Response({"count": len(results), "jobs": results}, status=201)

    @action(detail=False, methods=["post"])
    def batch(self, request):
        return self._create_batch(request)


    queryset = WorkEntry.objects.select_related(
        "employee",
        "house",
        "service",
        "service__department",
        "special_project",
        "extra_check",
        "shared_villa_source__charge",
    ).all()

    serializer_class = WorkEntrySerializer

    filterset_fields = [
        "ownership",
        "house",
        "house__customer",
        "employee",
        "service",
        "service__department",
        "work_date",
        "special_project",
        "extra_check",
        "is_special",
    ]

    search_fields = [
        "employee__first_name",
        "employee__last_name",
        "house__name",
        "service__name",
        "special_project__title",
        "extra_check__title",
        "description",
    ]

    ordering_fields = [
        "work_date",
        "hours",
        "employee_cost",
        "customer_charge",
    ]

    def create(self, request, *args, **kwargs):
        if isinstance(request.data, list):
            return self._create_batch(request)
        many = False

        serializer = self.get_serializer(
            data=request.data,
            many=many
        )

        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)

        headers = self.get_success_headers(serializer.data)

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED,
            headers=headers
        )



from rest_framework import viewsets
from .permissions import BusinessAccess, TechnicianReadAccess, TechnicianEntryAccess, is_technician

from .models import Supplier, SupplierPayment, CustomerPayment

from .serializers import (
    SupplierSerializer,
    SupplierPaymentSerializer,
    CustomerPaymentSerializer,
)


class SupplierViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Supplier.objects.all().order_by("name")
    serializer_class = SupplierSerializer
    permission_classes = [BusinessAccess]


class SupplierPaymentViewSet(ConfidentialListMixin, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    confidential_paths = ('invoice__house__customer__is_confidential', 'invoice__special_project__house__customer__is_confidential',
                          'invoice__villa_shared_charge__allocations__customer__is_confidential')
    def get_queryset(self):
        if self.request.query_params.get("scope") == "supplier-ledger" and not is_technician(self.request.user) and self.action == "list":
            return self.queryset.all()
        return super().get_queryset()

    def perform_create(self, serializer):
        if not self.request.user.has_perm("core.add_supplierpayment"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You do not have permission to add payments.")
        try:
            with transaction.atomic():
                invoice = serializer.validated_data.get("invoice")
                if invoice is not None and (self.request.query_params.get("scope") != "supplier-ledger" or is_technician(self.request.user)) and not Invoice.objects.filter(pk=invoice.pk).exclude(
                    house__customer__is_confidential=True
                ).exclude(special_project__house__customer__is_confidential=True).exclude(
                    villa_shared_charge__allocations__customer__is_confidential=True
                ).exists():
                    raise APIValidationError({"invoice": "Select an accessible invoice."})
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    queryset = (
        SupplierPayment.objects
        .select_related("supplier", "invoice__house__customer")
        .all()
        .order_by("-payment_date", "-id")
    )
    serializer_class = SupplierPaymentSerializer
    permission_classes = [BusinessAccess]
    filterset_fields = {"supplier": ["exact"], "invoice": ["exact", "isnull"], "payment_date": ["exact"]}
    search_fields = ["supplier__name", "invoice__invoice_number", "reference", "notes"]
    ordering_fields = ["payment_date", "amount"]


    @action(detail=False, methods=["post"], url_path="bulk-pay")
    def bulk_pay(self, request):
        """Settle selected outstanding invoices in one atomic operation."""
        from decimal import Decimal
        from django.db.models import Sum
        from rest_framework import serializers
        from rest_framework.exceptions import PermissionDenied
        from uuid import uuid4

        if not request.user.has_perm("core.add_supplierpayment"):
            raise PermissionDenied("You do not have permission to add payments.")

        class BulkPaymentInput(serializers.Serializer):
            supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all())
            invoice_ids = serializers.ListField(
                child=serializers.IntegerField(min_value=1), min_length=1, max_length=500
            )
            payment_date = serializers.DateField()
            notes = serializers.CharField(required=False, allow_blank=True, default="")
            receipt = serializers.FileField(required=False, validators=SupplierPayment._meta.get_field("receipt").validators)

        incoming = request.data
        if hasattr(incoming, "getlist"):
            incoming = {**{key: incoming.get(key) for key in incoming.keys()}, "invoice_ids": incoming.getlist("invoice_ids")}
        payload = BulkPaymentInput(data=incoming)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        ids = data["invoice_ids"]
        if len(ids) != len(set(ids)):
            raise APIValidationError({"invoice_ids": "Duplicate invoices are not allowed."})
        batch = uuid4().hex
        payments = []
        total = Decimal("0.00")
        try:
            with transaction.atomic():
                invoice_query = Invoice.objects.select_for_update(of=("self",)).filter(
                    pk__in=ids, supplier=data["supplier"]
                )
                if request.query_params.get("scope") != "supplier-ledger" or is_technician(request.user):
                    invoice_query = invoice_query.exclude(house__customer__is_confidential=True).exclude(
                        special_project__house__customer__is_confidential=True).exclude(
                        villa_shared_charge__allocations__customer__is_confidential=True)
                invoices = list(invoice_query.order_by("pk"))
                if len(invoices) != len(ids):
                    raise APIValidationError({"invoice_ids": "Select accessible invoices belonging to this supplier."})
                for invoice in invoices:
                    paid = SupplierPayment.objects.filter(invoice=invoice).aggregate(
                        total=Sum("amount")
                    )["total"] or Decimal("0.00")
                    outstanding = invoice.amount - paid
                    if outstanding <= 0:
                        raise APIValidationError({"invoice_ids": f"Invoice {invoice.invoice_number} has no outstanding balance."})
                    payment = SupplierPayment.objects.create(
                        supplier=data["supplier"], invoice=invoice,
                        payment_date=data["payment_date"], amount=outstanding,
                        notes=f"Bulk payment {batch}\n{data['notes']}".strip(),
                        receipt=(payments[0].receipt.name if payments and payments[0].receipt else data.get("receipt") if not payments else None),
                    )
                    payments.append(payment)
                    total += outstanding
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        return Response({
            "batch": batch, "total": str(total), "count": len(payments),
            "payments": self.get_serializer(payments, many=True).data,
        }, status=201)


class CustomerPaymentViewSet(ConfidentialListMixin, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    confidential_paths = ('customer__is_confidential', 'invoice__house__customer__is_confidential', 'invoice__special_project__house__customer__is_confidential')
    def perform_create(self, serializer):
        if not self.request.user.has_perm("core.add_customerpayment"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You do not have permission to add payments.")
        try:
            with transaction.atomic():
                customer = serializer.validated_data["customer"]
                if customer.is_confidential:
                    raise APIValidationError({"customer": "Select an accessible customer."})
                if serializer.validated_data.get("invoice") is not None:
                    raise APIValidationError({"invoice": "Register a general customer payment without an invoice."})
                serializer.save()
        except ModelValidationError as exc:
            raise APIValidationError(getattr(exc, "message_dict", exc.messages))

    queryset = (
        CustomerPayment.objects
        .select_related("customer", "invoice")
        .all()
        .order_by("-payment_date", "-id")
    )
    serializer_class = CustomerPaymentSerializer
    permission_classes = [BusinessAccess]
    filterset_fields = {"customer": ["exact"], "invoice": ["exact", "isnull"], "payment_date": ["exact"]}
    search_fields = ["customer__name", "invoice__invoice_number", "reference", "notes"]
    ordering_fields = ["payment_date", "amount"]



class InvoiceViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential', 'special_project__house__customer__is_confidential',
                          'villa_shared_charge__allocations__customer__is_confidential')

    @action(detail=False, methods=["post"], url_path="group-charge", permission_classes=[BusinessAccess],
            parser_classes=[JSONParser, FormParser, MultiPartParser])
    def group_charge(self, request):
        _require_shared_add_permission(request, "invoice")
        payload = VillaSharedInvoiceInputSerializer(data=_shared_invoice_input(request), context=self.get_serializer_context())
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        allocation = data["allocation"]
        invoice = None
        try:
            with transaction.atomic():
                group, _, selected, _ = _resolve_villa_group_selection(request, allocation, lock=True)
                invoice = data["invoice_serializer"].save()
                charge = _post_selected_villa_charge(group, selected, allocation, invoice=invoice)
                result = {"charge": VillaSharedChargeSerializer(charge).data,
                          "invoice": self.get_serializer(self.queryset.get(pk=invoice.pk)).data}
        except ModelValidationError as exc:
            _cleanup_failed_shared_invoice_attachment(invoice)
            raise APIValidationError(getattr(exc, "message_dict", exc.messages)) from exc
        except IntegrityError as exc:
            _cleanup_failed_shared_invoice_attachment(invoice)
            raise APIValidationError("Invoice could not be saved. Check for duplicate supplier and invoice number.") from exc
        except Exception:
            _cleanup_failed_shared_invoice_attachment(invoice)
            raise
        response = _villa_group_response(result)
        response.status_code = 201
        return response

    def get_queryset(self):
        if self.request.query_params.get("scope") == "supplier-ledger" and not is_technician(self.request.user) and self.action == "list":
            return self.queryset.all()
        return super().get_queryset()

    queryset = Invoice.objects.select_related(
        "department", "house__customer", "supplier",
        "special_project__house__customer", "villa_shared_charge",
    ).all()
    serializer_class = InvoiceSerializer
    filterset_fields = ["ownership", "department", "house", "house__customer", "supplier", "invoice_date", "special_project", "project_cost_type"]
    search_fields = ["supplier__name", "invoice_number", "description", "house__name", "house__customer__name", "special_project__title", "special_project__house__name", "special_project__house__customer__name"]
    ordering_fields = ["invoice_date", "amount", "supplier"]


class DepartmentCostViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = DepartmentCost.objects.select_related(
        "department",
        "house",
    ).all()
    serializer_class = DepartmentCostSerializer
    filterset_fields = ["department", "house", "cost_date"]
    search_fields = ["description", "notes"]
    ordering_fields = ["cost_date", "amount"]


class VillaFinancialSummaryViewSet(ConfidentialListMixin, viewsets.ReadOnlyModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    permission_classes = [BusinessAccess]
    queryset = VillaFinancialSummary.objects.select_related("house").all()
    serializer_class = VillaFinancialSummarySerializer
    filterset_fields = ["house", "period_type", "period_start"]
    ordering_fields = ["period_start", "period_type", "gross_margin"]


class DepartmentFinancialSummaryViewSet(ConfidentialListMixin, viewsets.ReadOnlyModelViewSet):
    def get_queryset(self):
        queryset = super().get_queryset()
        if Customer.objects.filter(is_confidential=True).exists():
            queryset = queryset.filter(house__isnull=False)
        return queryset

    confidential_paths = ('house__customer__is_confidential',)
    permission_classes = [BusinessAccess]
    queryset = DepartmentFinancialSummary.objects.select_related(
        "department",
        "house",
    ).all()
    serializer_class = DepartmentFinancialSummarySerializer
    filterset_fields = [
        "department",
        "house",
        "period_type",
        "period_start",
    ]
    ordering_fields = ["period_start", "period_type", "gross_margin"]



from datetime import timedelta

from django.db.models import Max
from django.utils import timezone
from rest_framework.views import APIView

from .models import (
    HouseInspection,
    HouseWaterReading,
    HouseWaterTankReading,
)

from .serializers import HouseInspectionSerializer


class HouseInspectionViewSet(BaseModelViewSet):
    permission_classes = [TechnicianEntryAccess]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_queryset(self):
        qs = super().get_queryset()
        if is_technician(self.request.user):
            qs = qs.filter(house__is_company_property=False, house__customer__isnull=False)
        return qs

    def perform_create(self, serializer):
        if is_technician(self.request.user):
            house = serializer.validated_data['house']
            if house.is_company_property or not house.customer_id:
                raise APIValidationError({'house': 'Select a customer villa.'})
            try:
                serializer.save(checked_by=self.request.user.get_username())
            except ModelValidationError as exc:
                raise APIValidationError(getattr(exc, "message_dict", exc.messages))
        else:
            super().perform_create(serializer)

    @action(detail=False, methods=["post"], url_path="batch")
    def batch(self, request):
        """Register several house inspections in a single transaction."""
        rows = request.data
        if request.content_type.startswith("multipart/form-data"):
            import json
            try:
                rows = json.loads(request.data.get("rows", ""))
            except (ValueError, TypeError):
                raise APIValidationError("Invalid inspection rows.")
            if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
                for index, row in enumerate(rows):
                    row["attachment_files"] = request.FILES.getlist(f"files_{index}")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 50 or any(not isinstance(row, dict) for row in rows):
            raise APIValidationError("Submit between 1 and 50 inspections.")
        serializers = []
        seen = set()
        for index, row in enumerate(rows):
            serializer = self.get_serializer(data=row)
            try:
                serializer.is_valid(raise_exception=True)
            except APIValidationError as exc:
                raise APIValidationError({"check": index + 1, "errors": exc.detail}) from exc
            house = serializer.validated_data["house"]
            key = (house.pk, serializer.validated_data.get("inspection_date"))
            if key in seen:
                raise APIValidationError({"check": index + 1, "errors": "Duplicate villa and inspection time."})
            seen.add(key)
            serializers.append(serializer)
        with transaction.atomic():
            for index, serializer in enumerate(serializers):
                try:
                    self.perform_create(serializer)
                except APIValidationError as exc:
                    raise APIValidationError({"check": index + 1, "errors": exc.detail}) from exc
        return Response([serializer.data for serializer in serializers], status=201)

    @action(detail=True, methods=["post"], permission_classes=[BusinessAccess], url_path="review")
    def review(self, request, pk=None):
        from rest_framework.exceptions import PermissionDenied
        if is_technician(request.user):
            raise PermissionDenied("Only managers can review inspections.")
        with transaction.atomic():
            inspection = HouseInspection.objects.select_for_update().get(pk=self.get_object().pk)
            if inspection.condition not in ("attention", "urgent"):
                raise APIValidationError("Only problematic inspections can be reviewed.")
            if inspection.reviewed_at is None:
                inspection.reviewed_at = timezone.now()
                inspection.reviewed_by = request.user.get_username()[:150]
                inspection.save(update_fields=["reviewed_at", "reviewed_by"])
        return Response(self.get_serializer(inspection).data)

    @action(detail=True, methods=["post"], permission_classes=[BusinessAccess], url_path="undo-review")
    def undo_review(self, request, pk=None):
        from rest_framework.exceptions import PermissionDenied
        if is_technician(request.user):
            raise PermissionDenied("Only managers can undo reviews.")
        with transaction.atomic():
            inspection = HouseInspection.objects.select_for_update().get(pk=self.get_object().pk)
            inspection.reviewed_at = None
            inspection.reviewed_by = ""
            inspection.save(update_fields=["reviewed_at", "reviewed_by"])
        return Response(self.get_serializer(inspection).data)

    queryset = HouseInspection.objects.select_related("house", "house__customer").prefetch_related("attachments").all()
    serializer_class = HouseInspectionSerializer

    filterset_fields = ["house", "condition"]
    search_fields = ["house__name", "checked_by", "notes"]
    ordering_fields = ["inspection_date", "created_at"]


class WeeklyChecksView(APIView):
    permission_classes = [TechnicianReadAccess]

    def get(self, request):
        now = timezone.now()
        deadline = now - timedelta(days=7)
        due_soon_cutoff = now - timedelta(days=5)

        houses = House.objects.select_related("customer").filter(is_company_property=False, customer__isnull=False)

        municipal_dates = dict(
            HouseWaterReading.objects.filter(reading_date__lte=now).values("house_id")
            .annotate(last_date=Max("reading_date"))
            .values_list("house_id", "last_date")
        )

        tank_dates = dict(
            HouseWaterTankReading.objects.filter(reading_date__lte=now).values("tank__house_id")
            .annotate(last_date=Max("reading_date"))
            .values_list("tank__house_id", "last_date")
        )

        inspection_dates = dict(
            HouseInspection.objects
            .filter(inspection_date__lte=now)
            .values("house_id")
            .annotate(last_date=Max("inspection_date"))
            .values_list("house_id", "last_date")
        )

        results = []

        for house in houses:
            municipal = municipal_dates.get(house.id)
            tank = tank_dates.get(house.id)

            water_dates = [
                value
                for value in [municipal, tank]
                if value is not None and value <= now
            ]

            last_water = max(water_dates) if water_dates else None
            last_house = inspection_dates.get(house.id)

            if last_house and last_house > now:
                last_house = None

            water_missing = (
                last_water is None or last_water <= deadline
            )

            house_missing = (
                last_house is None or last_house <= deadline
            )

            if water_missing or house_missing:
                status_value = "overdue"
            elif (
                last_water <= due_soon_cutoff
                or last_house <= due_soon_cutoff
            ):
                status_value = "due_soon"
            else:
                status_value = "complete"

            results.append({
                "house_id": house.id,
                "house_name": house.name,
                "customer_name": "" if is_technician(request.user) else house.customer.name,
                "area": house.area,
                "last_water_check": (
                    last_water.isoformat() if last_water else None
                ),
                "last_house_check": (
                    last_house.isoformat() if last_house else None
                ),
                "next_water_due": (
                    (last_water + timedelta(days=7)).isoformat()
                    if last_water else None
                ),
                "next_house_due": (
                    (last_house + timedelta(days=7)).isoformat()
                    if last_house else None
                ),
                "water_missing": water_missing,
                "house_missing": house_missing,
                "status": status_value,
            })

        status_order = {
            "overdue": 0,
            "due_soon": 1,
            "complete": 2,
        }

        results.sort(
            key=lambda item: (
                status_order[item["status"]],
                min(item["last_house_check"] or "", item["last_water_check"] or ""),
                item["house_name"].lower(),
            )
        )

        return Response({
            "summary": {
                "total": len(results),
                "complete": sum(
                    item["status"] == "complete"
                    for item in results
                ),
                "due_soon": sum(
                    item["status"] == "due_soon"
                    for item in results
                ),
                "overdue": sum(
                    item["status"] == "overdue"
                    for item in results
                ),
            },
            "results": results,
        })


from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser

from .models import ImportantJobReminder
from .serializers import ImportantJobReminderSerializer


class ImportantJobReminderViewSet(
    viewsets.ModelViewSet
):

    serializer_class = ImportantJobReminderSerializer

    permission_classes = [BusinessAccess, IsAdminUser]

    def get_queryset(self):

        queryset = (
            ImportantJobReminder.objects
            .select_related("customer")
        )

        completed = self.request.query_params.get(
            "completed",
            "false",
        )

        if completed == "false":

            queryset = queryset.filter(
                completed=False
            ).order_by(
                "deadline",
                "id",
            )

        elif completed == "true":

            queryset = queryset.filter(
                completed=True
            ).order_by(
                "-completed_at",
                "-id",
            )

        else:

            queryset = queryset.order_by(
                "completed",
                "deadline",
                "id",
            )

        return queryset

    def get_object(self):

        # Allow completed jobs to be reopened,
        # even when the default list shows pending jobs.

        from django.shortcuts import get_object_or_404

        obj = get_object_or_404(
            ImportantJobReminder.objects.select_related(
                "customer"
            ),
            pk=self.kwargs["pk"],
        )

        self.check_object_permissions(
            self.request,
            obj,
        )

        return obj

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):

        job = self.get_object()

        job.completed = True
        job.save()

        return Response(
            self.get_serializer(job).data
        )

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):

        job = self.get_object()

        job.completed = False
        job.save()

        return Response(
            self.get_serializer(job).data
        )


from rest_framework import viewsets, filters
from rest_framework.permissions import IsAdminUser

from .models import Company_Gas
from .serializers import CompanyGasSerializer


class CompanyGasViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):

    serializer_class = CompanyGasSerializer

    permission_classes = [BusinessAccess, IsAdminUser]

    queryset = Company_Gas.objects.select_related(
        "employee",
        "employee__department",
    ).order_by("-date", "-id")

    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    search_fields = [
        "employee__first_name",
        "employee__last_name",
        "employee__department__name",
        "gas_type",
        "notes",
    ]

    ordering_fields = [
        "date",
        "price_total",
        "gas_type",
        "employee__last_name",
    ]

    ordering = ["-date", "-id"]

    def get_queryset(self):

        queryset = super().get_queryset()

        employee = self.request.query_params.get("employee")
        department = self.request.query_params.get("department")
        gas_type = self.request.query_params.get("gas_type")
        year = self.request.query_params.get("year")
        month = self.request.query_params.get("month")

        if employee and employee.isdigit():
            queryset = queryset.filter(employee_id=int(employee))

        if department and department.isdigit():
            queryset = queryset.filter(
                employee__department_id=int(department)
            )

        if gas_type:
            queryset = queryset.filter(gas_type=gas_type)

        if year and year.isdigit():
            queryset = queryset.filter(date__year=int(year))

        if month and month.isdigit():
            if 1 <= int(month) <= 12:
                queryset = queryset.filter(date__month=int(month))

        return queryset


from .models import IKA, IkaGift
from .serializers import IKASerializer, IkaGiftSerializer

class IKAViewSet(BaseModelViewSet):
    permission_classes = [BusinessAccess, IsAdminUser]
    queryset = IKA.objects.filter(period__isnull=False).select_related("employee")
    serializer_class = IKASerializer
    filterset_fields = ["employee", "period"]

class IkaGiftViewSet(IKAViewSet):
    queryset = IkaGift.objects.filter(period__isnull=False).select_related("employee")
    serializer_class = IkaGiftSerializer

from .models import SpecialProject
from .serializers import SpecialProjectSerializer

class SpecialProjectViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = SpecialProject.objects.select_related("house", "house__customer").all()
    serializer_class = SpecialProjectSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["house", "status", "billing_method"]
    search_fields = ["title", "house__name", "house__customer__name"]

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.get_queryset().select_for_update().get(pk=self.get_object().pk)
        return super().update(request, *args, **kwargs)


from .models import ExtraCheck
from .serializers import ExtraCheckSerializer


class ExtraCheckViewSet(BaseModelViewSet):
    confidential_paths = ('house__customer__is_confidential',)
    queryset = ExtraCheck.objects.select_related("house", "house__customer").all()
    serializer_class = ExtraCheckSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ["house", "house__customer", "check_date"]
    search_fields = ["title", "description", "house__name", "house__customer__name"]
    ordering_fields = ["check_date", "flat_fee", "created_at"]

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.get_queryset().select_for_update().get(pk=self.get_object().pk)
        return super().update(request, *args, **kwargs)


from .models import PendingInvoice
from .serializers import (PendingInvoiceSerializer, PendingInvoiceUploadSerializer,
                          PendingInvoiceConfirmationSerializer)


class PendingInvoiceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin,
                            viewsets.GenericViewSet):
    permission_classes = [BusinessAccess]
    serializer_class = PendingInvoiceSerializer
    parser_classes = [JSONParser, FormParser, MultiPartParser]
    queryset = PendingInvoice.objects.filter(confirmed_at__isnull=True).order_by('created_at', 'pk')

    @action(detail=False, methods=['post'], url_path='bulk-delete')
    def bulk_delete(self, request):
        ids = request.data.get('ids') if isinstance(request.data, dict) else None
        if not isinstance(ids, list) or not ids or any(type(pk) is not int or pk <= 0 for pk in ids):
            raise APIValidationError('Select valid pending invoice IDs.')
        ids = set(ids)
        with transaction.atomic():
            rows = list(self.get_queryset().filter(
                pk__in=ids, registered_invoice__isnull=True
            ).select_for_update().order_by('pk'))
            if {row.pk for row in rows} != ids:
                raise APIValidationError('Some invoices are no longer pending. Refresh and try again.')
            for row in rows:
                self.check_object_permissions(request, row)
            # Keep source files in storage; deleting queue records must not
            # accidentally remove an attachment used elsewhere.
            self.get_queryset().filter(pk__in=ids, registered_invoice__isnull=True).delete()
        return Response({'deleted': len(rows)})

    def create(self, request):
        serializer = PendingInvoiceUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data['attachment']
        pending = PendingInvoice.objects.create(
            source=serializer.validated_data['source'], attachment=upload,
            original_filename=upload.name[:255], uploaded_by=request.user,
        )
        return Response(self.get_serializer(pending).data, status=201)

    @action(detail=True, methods=["post"])
    def recognize(self, request, pk=None):
        import logging
        import os
        from django.db import connection, models
        from django.shortcuts import get_object_or_404
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [72819453])
                    if not cursor.fetchone()[0]:
                        return Response({"detail": "OCR is busy. Retry shortly."}, status=409)
            else:
                # SQLite obtains a write lock before reading the OCR state.
                PendingInvoice.objects.filter(pk=pk, confirmed_at__isnull=True).update(ocr_status=models.F("ocr_status"))
            pending = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
            self.check_object_permissions(request, pending)
            if pending.ocr_status == PendingInvoice.OCRStatus.READY:
                return Response(self.get_serializer(pending).data)
            os.environ["OMP_THREAD_LIMIT"] = "1"
            try:
                from .invoice_ocr import suggest_document
                with pending.attachment.open("rb") as original:
                    suggestions = suggest_document(original.read(20 * 1024 * 1024 + 1))
                for field in ('suggested_supplier', 'suggested_supplier_name',
                              'suggested_tax_number', 'suggested_invoice_number',
                              'suggested_invoice_date', 'suggested_amount', 'review_notes'):
                    if field in suggestions:
                        value = suggestions[field]
                        model_field = PendingInvoice._meta.get_field(field)
                        if isinstance(value, str) and model_field.max_length:
                            value = value[:model_field.max_length]
                        setattr(pending, field, value)
                pending.ocr_status = PendingInvoice.OCRStatus.READY
                pending.save()
            except Exception:
                logging.getLogger(__name__).exception('OCR failed for pending invoice %s', pending.pk)
                PendingInvoice.objects.filter(pk=pending.pk).update(
                    ocr_status=PendingInvoice.OCRStatus.FAILED,
                    review_notes='OCR unavailable. Enter invoice details manually.',
                )
                pending.refresh_from_db()
            return Response(self.get_serializer(pending).data)

    @action(detail=True, methods=['get'])
    def preview(self, request, pk=None):
        from django.http import FileResponse
        from pathlib import Path
        pending = self.get_object()
        suffix = Path(pending.attachment.name).suffix.lower()
        mime = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg',
                '.jpeg': 'image/jpeg', '.png': 'image/png'}.get(suffix, 'application/octet-stream')
        response = FileResponse(pending.attachment.open('rb'), content_type=mime,
                                filename='invoice' + suffix)
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        from django.core.files.base import ContentFile
        from django.db import IntegrityError
        from pathlib import Path
        from django.shortcuts import get_object_or_404
        if not isinstance(request.data, dict) or request.data.get('confirmed') is not True:
            raise APIValidationError('Explicit invoice confirmation is required.')
        shared_invoice = None
        try:
            with transaction.atomic():
                pending = get_object_or_404(PendingInvoice.objects.select_for_update(), pk=pk)
                self.check_object_permissions(request, pending)
                if pending.confirmed_at is not None:
                    raise APIValidationError('This document has already been confirmed.')
                if request.data.get("allocation") is not None:
                    _require_shared_add_permission(request, "invoice")
                    if request.data.get("company_fuel") or request.data.get("special_project"):
                        raise APIValidationError("Fuel and construction invoices cannot be allocated as shared expenses.")
                    payload = VillaSharedInvoiceInputSerializer(
                        data={"allocation": request.data["allocation"], "invoice": {
                            key: request.data[key] for key in (
                                "supplier", "invoice_number", "invoice_date", "amount", "department", "description"
                            ) if key in request.data
                        }},
                        context=self.get_serializer_context(),
                    )
                    payload.is_valid(raise_exception=True)
                    data = payload.validated_data
                    allocation = data["allocation"]
                    group, _, selected, _ = _resolve_villa_group_selection(request, allocation, lock=True)
                    with pending.attachment.open("rb") as original:
                        attachment = ContentFile(original.read(), name="invoice" + Path(pending.attachment.name).suffix.lower())
                    shared_invoice = data["invoice_serializer"].save(attachment=attachment)
                    charge = _post_selected_villa_charge(group, selected, allocation, invoice=shared_invoice)
                    pending.registered_invoice = shared_invoice
                    pending.confirmed_at = timezone.now()
                    pending.confirmed_by = request.user
                    pending.save(update_fields=["registered_invoice", "confirmed_at", "confirmed_by", "updated_at"])
                    result = {"invoice": InvoiceSerializer(Invoice.objects.select_related("villa_shared_charge").get(pk=shared_invoice.pk), context=self.get_serializer_context()).data,
                              "charge": VillaSharedChargeSerializer(charge).data}
                    response = _villa_group_response(result)
                    response.status_code = 201
                    return response
                if request.data.get('company_fuel') is True:
                    if request.data.get('ownership') != 'company' or request.data.get('special_project'):
                        raise APIValidationError('Fuel must be a company expense without a construction project.')
                    fuel_serializer = CompanyGasSerializer(data={
                        'employee': request.data.get('fuel_employee'),
                        'gas_type': request.data.get('gas_type') or 'other',
                        'price_total': request.data.get('amount'),
                        'date': request.data.get('invoice_date'),
                        'notes': ' '.join(filter(None, [
                            str(request.data.get('description') or ''),
                            str(request.data.get('invoice_number') or ''),
                            pending.original_filename,
                        ])),
                    }, context=self.get_serializer_context())
                    fuel_serializer.is_valid(raise_exception=True)
                    suffix = Path(pending.attachment.name).suffix.lower()
                    with pending.attachment.open('rb') as original:
                        if suffix == '.pdf':
                            fuel_pdf = ContentFile(original.read(), name='fuel.pdf')
                        else:
                            from PIL import Image, ImageOps
                            from io import BytesIO
                            try:
                                with Image.open(original) as image:
                                    output = BytesIO()
                                    ImageOps.exif_transpose(image).convert('RGB').save(output, format='PDF')
                                fuel_pdf = ContentFile(output.getvalue(), name='fuel.pdf')
                            except (OSError, ValueError) as exc:
                                raise APIValidationError('Could not convert fuel receipt to PDF.') from exc
                    fuel = fuel_serializer.save(invoice_pdf=fuel_pdf)
                    pending.confirmed_at = timezone.now()
                    pending.confirmed_by = request.user
                    pending.save(update_fields=['confirmed_at', 'confirmed_by', 'updated_at'])
                    return Response(CompanyGasSerializer(fuel, context=self.get_serializer_context()).data, status=201)
                data = {key: request.data[key] for key in (
                    'supplier', 'invoice_number', 'invoice_date', 'amount', 'department',
                    'ownership', 'house', 'description', 'special_project', 'project_cost_type'
                ) if key in request.data}
                serializer = PendingInvoiceConfirmationSerializer(data=data, context=self.get_serializer_context())
                serializer.is_valid(raise_exception=True)
                with pending.attachment.open('rb') as original:
                    attachment = ContentFile(original.read(), name='invoice' + Path(pending.attachment.name).suffix.lower())
                invoice = serializer.save(attachment=attachment)
                pending.registered_invoice = invoice
                pending.confirmed_at = timezone.now()
                pending.confirmed_by = request.user
                pending.save(update_fields=['registered_invoice', 'confirmed_at', 'confirmed_by', 'updated_at'])
        except ModelValidationError as exc:
            _cleanup_failed_shared_invoice_attachment(shared_invoice)
            raise APIValidationError(getattr(exc, 'message_dict', exc.messages))
        except IntegrityError as exc:
            _cleanup_failed_shared_invoice_attachment(shared_invoice)
            raise APIValidationError('Invoice could not be registered. Check for duplicate supplier and invoice number.') from exc
        except Exception:
            _cleanup_failed_shared_invoice_attachment(shared_invoice)
            raise
        return Response(InvoiceSerializer(invoice, context=self.get_serializer_context()).data, status=201)
