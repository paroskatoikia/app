from pathlib import Path
from urllib.parse import urlencode

from django.core import signing
from django.core.files.storage import FileSystemStorage, default_storage
from django.http import FileResponse, Http404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


SIGNING_SALT = "private-media"
LINK_MAX_AGE = 3600


class PrivateMediaStorage(FileSystemStorage):

    def url(self, name):
        name = str(name).replace("\\", "/")

        token = signing.dumps(
            name,
            salt=SIGNING_SALT,
        )

        return super().url(name) + "?" + urlencode({
            "token": token,
        })


@never_cache
@require_safe
def serve_private_media(request, name):

    if not isinstance(default_storage, PrivateMediaStorage):
        raise Http404()

    try:
        signed_name = signing.loads(
            request.GET.get("token", ""),
            salt=SIGNING_SALT,
            max_age=LINK_MAX_AGE,
        )
    except signing.BadSignature:
        raise Http404()

    if signed_name != name:
        raise Http404()

    try:
        file = default_storage.open(name, "rb")
    except (FileNotFoundError, IsADirectoryError):
        raise Http404()

    filename = Path(name).name

    inline_types = {
        ".pdf": "application/pdf",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
    }

    content_type = inline_types.get(
        Path(filename).suffix.lower()
    )

    response = FileResponse(
        file,
        filename=filename,
        as_attachment=content_type is None,
        content_type=content_type or "application/octet-stream",
    )

    response["X-Content-Type-Options"] = "nosniff"
    response["Referrer-Policy"] = "no-referrer"

    return response