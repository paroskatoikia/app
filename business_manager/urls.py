from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from .media_storage import serve_private_media


urlpatterns = [
    path("admin/", admin.site.urls),
    path("_nested_admin/", include("nested_admin.urls")),
    path("api/", include("core.urls")),
]


# Private media storage on Render
if settings.STORAGES["default"]["BACKEND"] == (
    "business_manager.media_storage.PrivateMediaStorage"
):
    urlpatterns += [
        path(
            "media/<path:name>",
            serve_private_media,
            name="private_media",
        ),
    ]

# Local development
elif settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )