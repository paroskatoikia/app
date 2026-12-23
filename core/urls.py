from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .permissions import BusinessAccess, is_technician

from .views import (
    CustomerViewSet, HouseViewSet, VillaProgramViewSet, DepartmentViewSet,
    ServiceCategoryViewSet, VillaServicePriceViewSet, EmployeeViewSet,
    WorkEntryViewSet, InvoiceViewSet, DepartmentCostViewSet,
    VillaFinancialSummaryViewSet, DepartmentFinancialSummaryViewSet,
    SupplierViewSet, SupplierPaymentViewSet, CustomerPaymentViewSet,
    HouseInspectionViewSet, WeeklyChecksView, ImportantJobReminderViewSet,
    CompanyGasViewSet, IKAViewSet, IkaGiftViewSet, SpecialProjectViewSet,
)

from .views import ExtraCheckViewSet, PendingInvoiceViewSet, EmployeeGroupViewSet
from .views import GroupedVillaViewSet
from .views import PoolMaintenanceView

# Monthly archive
from .views import MonthlyArchiveViewSet

from .weekly_checks_api import (
    HouseWaterReadingViewSet,
    HouseWaterTankViewSet,
    HouseWaterTankReadingViewSet,
)

from .business_overview_export import export_business_overview
from .storage_api import StorageManagerView
from .projections import ProjectionBaselineView

from .confidential_api import (
    ConfidentialUnlockView,
    ConfidentialStatusView,
    ConfidentialLockView,
    ConfidentialRecordsView,
    ConfidentialStatementView,
)


class BusinessOverviewExportView(APIView):
    permission_classes = [BusinessAccess]

    def get(self, request):
        return export_business_overview()


class RestrictedStorageManagerView(StorageManagerView):
    permission_classes = [
        BusinessAccess,
        *StorageManagerView.permission_classes
    ]


class CurrentUserView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        technician = is_technician(request.user)

        return Response({
            'username': request.user.get_username(),
            'role': 'technician' if technician else 'business',
            'can_archive': request.user.is_staff and not technician,
        })


class BusinessRouter(DefaultRouter):
    def get_api_root_view(self, api_urls=None):
        view = super().get_api_root_view(api_urls)

        return self.APIRootView.as_view(
            api_root_dict=view.initkwargs['api_root_dict'],
            permission_classes=[BusinessAccess]
        )


router = BusinessRouter()

router.register('customers', CustomerViewSet, basename='customer')
router.register('villas', HouseViewSet, basename='villa')
router.register('programs', VillaProgramViewSet, basename='program')
router.register('departments', DepartmentViewSet, basename='department')
router.register('services', ServiceCategoryViewSet, basename='service-category')
router.register('service-prices', VillaServicePriceViewSet, basename='service-price')
router.register('employees', EmployeeViewSet, basename='employee')
router.register('employee-groups', EmployeeGroupViewSet, basename='employee-group')
router.register('grouped-villas', GroupedVillaViewSet, basename='grouped-villa')
router.register('work-entries', WorkEntryViewSet, basename='work-entry')
router.register('extra-checks', ExtraCheckViewSet, basename='extra-check')
router.register('invoices', InvoiceViewSet, basename='invoice')
router.register('pending-invoices', PendingInvoiceViewSet, basename='pending-invoice')
router.register('department-costs', DepartmentCostViewSet, basename='department-cost')
router.register('villa-financial-summaries', VillaFinancialSummaryViewSet, basename='villa-financial-summary')
router.register('department-financial-summaries', DepartmentFinancialSummaryViewSet, basename='department-financial-summary')
router.register('suppliers', SupplierViewSet, basename='supplier')
router.register('supplier-payments', SupplierPaymentViewSet, basename='supplier-payment')
router.register('customer-payments', CustomerPaymentViewSet, basename='customer-payment')
router.register('house-inspections', HouseInspectionViewSet, basename='house-inspections')
router.register('water-readings', HouseWaterReadingViewSet, basename='water-readings')
router.register('water-tanks', HouseWaterTankViewSet, basename='water-tanks')
router.register('water-tank-readings', HouseWaterTankReadingViewSet, basename='water-tank-readings')
router.register('important-job-reminders', ImportantJobReminderViewSet, basename='important-job-reminders')
router.register('company-gas', CompanyGasViewSet, basename='company-gas')
router.register('ika', IKAViewSet, basename='ika')
router.register('ika-gifts', IkaGiftViewSet, basename='ika-gift')
router.register('special-projects', SpecialProjectViewSet, basename='special-project')


from .customer_profile import CustomerProfileView

urlpatterns = [
    path("customer-profiles/", CustomerProfileView.as_view(), name="customer-profiles"),
    path("customer-profiles/<int:pk>/", CustomerProfileView.as_view(), name="customer-profile-detail"),
    path(
        'confidential/unlock/',
        ConfidentialUnlockView.as_view(),
        name='confidential-unlock'
    ),
    path(
        'confidential/status/',
        ConfidentialStatusView.as_view(),
        name='confidential-status'
    ),
    path(
        'confidential/lock/',
        ConfidentialLockView.as_view(),
        name='confidential-lock'
    ),
    path(
        'confidential/records/<str:dataset>/',
        ConfidentialRecordsView.as_view(),
        name='confidential-records'
    ),
    path(
        'confidential/statements/<int:customer_id>/<str:output_format>/',
        ConfidentialStatementView.as_view(),
        name='confidential-statement'
    ),
    path(
        'projections/baseline/',
        ProjectionBaselineView.as_view(),
        name='projection-baseline'
    ),
    path(
        'business-export/',
        BusinessOverviewExportView.as_view(),
        name='business-overview-export'
    ),
    path(
        'weekly-checks/',
        WeeklyChecksView.as_view(),
        name='weekly-checks'
    ),
    path(
        'pool-maintenance/',
        PoolMaintenanceView.as_view(),
        name='pool-maintenance'
    ),
    path(
        'storage/',
        RestrictedStorageManagerView.as_view(),
        name='storage-manager'
    ),

    # Monthly archive — storage status
    path(
        'monthly-archive/',
        MonthlyArchiveViewSet.as_view({'get': 'list'}),
        name='monthly-archive-status'
    ),

    # Monthly archive — single month or all pending months
    path(
        'monthly-archive/export/',
        MonthlyArchiveViewSet.as_view({'get': 'export'}),
        name='monthly-archive-export'
    ),

    # Monthly archive — protected manual file deletion
    path(
        'monthly-archive/delete-files/',
        MonthlyArchiveViewSet.as_view({'post': 'delete_files'}),
        name='monthly-archive-delete-files'
    ),

    path(
        'auth/me/',
        CurrentUserView.as_view(),
        name='current-user'
    ),
    path(
        'auth/login/',
        TokenObtainPairView.as_view(),
        name='token_obtain_pair'
    ),
    path(
        'auth/refresh/',
        TokenRefreshView.as_view(),
        name='token_refresh'
    ),

    path('', include(router.urls)),
]