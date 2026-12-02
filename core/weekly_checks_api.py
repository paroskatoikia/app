from django.utils import timezone
from django.db import transaction
from django.core.exceptions import ValidationError as ModelValidationError

from rest_framework import serializers, viewsets
from rest_framework.parsers import JSONParser, MultiPartParser, FormParser

from .permissions import (
    TechnicianReadAccess,
    TechnicianEntryAccess,
    is_technician,
)

from .models import (
    HouseWaterReading,
    HouseWaterTank,
    HouseWaterTankReading,
    VisitAttachment,
)

from .serializers import (
    VisitAttachmentSerializer,
    validate_visit_uploads,
)


class PastReadingMixin:
    def validate_reading_date(self, value):
        if value > timezone.now():
            raise serializers.ValidationError(
                'Reading date cannot be in the future.'
            )
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        request = self.context.get('request')

        if request and is_technician(request.user):
            tank = attrs.get('tank')
            house = tank.house if tank else attrs.get('house')

            if not house or house.is_company_property or not house.customer_id:
                raise serializers.ValidationError(
                    'Select a customer villa.'
                )

        return attrs


class ReadingAttachmentMixin:

    attachment_parent_field = None

    def to_internal_value(self, data):
        if hasattr(data, 'getlist'):
            uploads = data.getlist('attachment_files')

            if uploads:
                data = data.copy()

                for index, upload in enumerate(uploads):
                    data[f'attachment_files[{index}]'] = upload

        return super().to_internal_value(data)

    def validate_attachment_files(self, files):
        return validate_visit_uploads(files)

    def validate(self, attrs):
        attrs = super().validate(attrs)

        if self.instance is not None and attrs.get('attachment_files'):
            raise serializers.ValidationError({
                'attachment_files':
                    'Attachments can only be uploaded when creating a reading.'
            })

        return attrs

    def create(self, validated_data):
        uploads = validated_data.pop('attachment_files', [])
        saved_files = []

        try:
            with transaction.atomic():

                reading = super().create(validated_data)

                for upload in uploads:

                    attachment = VisitAttachment(
                        **{
                            self.attachment_parent_field: reading
                        }
                    )

                    attachment.file = upload

                    attachment.full_clean()

                    attachment.file.save(
                        upload.name,
                        upload,
                        save=False,
                    )

                    saved_files.append((
                        attachment.file.storage,
                        attachment.file.name,
                    ))

                    attachment.save()

                return reading

        except Exception as exc:

            for storage, filename in reversed(saved_files):
                try:
                    storage.delete(filename)
                except Exception:
                    pass

            if isinstance(exc, ModelValidationError):
                if hasattr(exc, 'message_dict'):
                    raise serializers.ValidationError(
                        exc.message_dict
                    ) from exc

                raise serializers.ValidationError(
                    exc.messages
                ) from exc

            raise

    def update(self, instance, validated_data):
        validated_data.pop('attachment_files', None)

        return super().update(
            instance,
            validated_data,
        )


class HouseWaterReadingSerializer(
    ReadingAttachmentMixin,
    PastReadingMixin,
    serializers.ModelSerializer,
):

    attachment_parent_field = 'water_reading'

    attachments = VisitAttachmentSerializer(
        many=True,
        read_only=True,
    )

    attachment_files = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        write_only=True,
        max_length=20,
    )

    class Meta:
        model = HouseWaterReading
        fields = '__all__'
        read_only_fields = ['created_at']


class HouseWaterTankSerializer(serializers.ModelSerializer):

    class Meta:
        model = HouseWaterTank
        fields = '__all__'


class HouseWaterTankReadingSerializer(
    ReadingAttachmentMixin,
    PastReadingMixin,
    serializers.ModelSerializer,
):

    attachment_parent_field = 'tank_reading'

    attachments = VisitAttachmentSerializer(
        many=True,
        read_only=True,
    )

    attachment_files = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        write_only=True,
        max_length=20,
    )

    class Meta:
        model = HouseWaterTankReading
        fields = '__all__'


class TechnicianReadingMixin:

    parser_classes = [
        JSONParser,
        MultiPartParser,
        FormParser,
    ]

    def perform_create(self, serializer):

        if is_technician(self.request.user):

            serializer.save(
                checked_by=self.request.user.get_username()[:150]
            )

        else:
            serializer.save()


class HouseWaterReadingViewSet(
    TechnicianReadingMixin,
    viewsets.ModelViewSet,
):

    permission_classes = [TechnicianEntryAccess]

    serializer_class = HouseWaterReadingSerializer

    queryset = (
        HouseWaterReading.objects
        .select_related('house')
        .prefetch_related('attachments')
        .all()
    )

    filterset_fields = ['house']

    def get_queryset(self):

        qs = super().get_queryset()

        if is_technician(self.request.user):

            qs = qs.filter(
                house__is_company_property=False,
                house__customer__isnull=False,
            )

        return qs


class HouseWaterTankViewSet(
    viewsets.ReadOnlyModelViewSet
):

    permission_classes = [TechnicianReadAccess]

    serializer_class = HouseWaterTankSerializer

    queryset = (
        HouseWaterTank.objects
        .select_related('house')
        .all()
    )

    pagination_class = None

    filterset_fields = ['house']

    def get_queryset(self):

        qs = super().get_queryset()

        if is_technician(self.request.user):

            qs = qs.filter(
                house__is_company_property=False,
                house__customer__isnull=False,
            )

        return qs


class HouseWaterTankReadingViewSet(
    TechnicianReadingMixin,
    viewsets.ModelViewSet,
):

    permission_classes = [TechnicianEntryAccess]

    serializer_class = HouseWaterTankReadingSerializer

    queryset = (
        HouseWaterTankReading.objects
        .select_related('tank', 'tank__house')
        .prefetch_related('attachments')
        .all()
    )

    filterset_fields = ['tank']

    def get_queryset(self):

        qs = super().get_queryset()

        if is_technician(self.request.user):

            qs = qs.filter(
                tank__house__is_company_property=False,
                tank__house__customer__isnull=False,
            )

        return qs
