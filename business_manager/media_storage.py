"""Private Render media storage and verified monthly attachment archiving."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage, default_storage
from django.http import FileResponse, Http404, HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


SIGNING_SALT = "private-media"
LINK_MAX_AGE = 3600


class PrivateMediaStorage(FileSystemStorage):
    @property
    def archive_metadata_dir(self):
        # Not inside MEDIA_ROOT, so signed-media URLs never expose metadata.
        return Path(self.location).resolve().parent / ".archived_media"

    def _marker(self, name):
        name = str(name).replace("\\", "/")
        key = hashlib.sha256(name.encode("utf-8")).hexdigest()
        return self.archive_metadata_dir / (key + ".json")

    def archive_info(self, name):
        """Return historical archive metadata (not a public API)."""
        try:
            value = json.loads(self._marker(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return value if value.get("source") == str(name).replace("\\", "/") else None

    def is_archived(self, name):
        return bool(self.archive_info(name)) and not self.exists(name)

    def is_name_available(self, name, max_length=None):
        # Never reuse an archived storage key: historical database FileFields
        # must not accidentally point at an unrelated new upload.
        return (
            not self._marker(name).is_file()
            and super().is_name_available(name, max_length=max_length)
        )

    def _check_disk(self):
        # This project mounts its Render disk at /var/data. Never fall back
        # to an ephemeral directory if that disk is unavailable.
        if os.getenv("RENDER") and not Path("/var/data").is_mount():
            raise ValidationError("The Render persistent disk is not mounted.")
        if Path(self.location).resolve() != Path(settings.MEDIA_ROOT).resolve():
            raise ValidationError("The storage location does not match MEDIA_ROOT.")

    @contextmanager
    def _storage_lock(self):
        """Process-wide lock shared by Render upload/delete operations.

        Imported lazily because local PyCharm development uses ordinary
        FileSystemStorage on Windows, where fcntl is not available.
        """
        import fcntl

        self._check_disk()
        folder = self.archive_metadata_dir
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (folder / ".storage.lock").open("a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def save(self, name, content, max_length=None):
        with self._storage_lock():
            return super().save(name, content, max_length=max_length)

    def delete(self, name):
        # Standard Django attachment replacement/deletion uses this method.
        # Monthly archiving itself uses archive_verified_files below.
        with self._storage_lock():
            return super().delete(name)

    def url(self, name):
        name = str(name).replace("\\", "/")
        token = signing.dumps(name, salt=SIGNING_SALT)
        return super().url(name) + "?" + urlencode({"token": token})

    def archive_verified_files(self, paths, *, month, receipt, user_id):
        """Delete only the same-day exported files, preserving every DB row.

        This is invoked only by the management-only, confirmed archive endpoint.
        Validate again while uploads and normal storage deletes are locked.
        Persist one small marker BEFORE unlinking each original attachment.
        """
        from core.monthly_archive import (
            SAME_DAY_MESSAGE, inventory, receipt_path, same_day_receipt,
            source_path, today, verified_deletion_paths, write_receipt,
        )

        with self._storage_lock():
            current_receipt = same_day_receipt(month, user_id)
            if current_receipt is None:
                raise ValidationError(SAME_DAY_MESSAGE, code="archive_same_day_required")
            if current_receipt != receipt:
                raise ValidationError("A newer export was made. Check the ZIP and try again.")

            verified = verified_deletion_paths(month, user_id)
            if set(verified) != set(paths):
                raise ValidationError("The monthly file list changed. Download it again.")

            # Also check customer/company/plot classification, not just paths.
            # A reassigned invoice must be re-exported to the right folder.
            recorded = {i["source"]: i for i in receipt["files"]}
            for item in inventory(month):
                previous = recorded.get(item["source"])
                if previous is None or (
                    sorted(tuple(x) for x in item["destinations"])
                    != sorted(tuple(x) for x in previous["destinations"])
                ):
                    raise ValidationError("The archive folder assignments changed. Download it again.")

            if same_day_receipt(month, user_id) != receipt:
                raise ValidationError(SAME_DAY_MESSAGE, code="archive_same_day_required")

            root = Path(self.location).resolve()
            removed = 0
            for path in verified:
                # The date could theoretically change during a large cleanup.
                if today().isoformat() != receipt["date"]:
                    raise ValidationError(SAME_DAY_MESSAGE, code="archive_same_day_required")
                name = path.relative_to(root).as_posix()
                original = source_path(name)
                entry = recorded[name]
                if not entry["deletable"] or not entry["sha256"]:
                    raise ValidationError("The attachment is not eligible for archive cleanup.")
                if not original.is_file() or original.stat().st_size != entry["size"]:
                    raise ValidationError("An attachment changed. Download the archive again.")

                # Record marker before unlink: even a crash after deletion
                # cannot allow a future upload to take this historical name.
                write_receipt(self._marker(name), {
                    "source": name,
                    "month": month,
                    "archived_on": today().isoformat(),
                    "user_id": int(user_id),
                    "sha256": entry["sha256"],
                    "size": entry["size"],
                    "archive_paths": entry["archive_paths"],
                })
                original.unlink()
                removed += 1

            # A subsequent cleanup requires a fresh download. The markers
            # remain permanently; the much larger attachments are gone.
            # Do not remove a newer receipt written by a concurrent download.
            if same_day_receipt(month, user_id) == receipt:
                receipt_path(month, user_id).unlink(missing_ok=True)
            return removed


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
        if default_storage.is_archived(name):
            info = default_storage.archive_info(name)
            # Old DB references remain intact. A valid signed link to an
            # archived file now explains where it is rather than giving 404.
            response = HttpResponse(
                "Αρχειοθετημένο αρχείο / Archived attachment\n"
                f"Archive month: {info['month']}\n"
                "The original document is in the company's offline monthly archive.",
                status=410,
                content_type="text/plain; charset=utf-8",
            )
            response["X-Content-Type-Options"] = "nosniff"
            response["Referrer-Policy"] = "no-referrer"
            return response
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
    content_type = inline_types.get(Path(filename).suffix.lower())
    response = FileResponse(
        file,
        filename=filename,
        as_attachment=content_type is None,
        content_type=content_type or "application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Referrer-Policy"] = "no-referrer"
    return response
