"""Normalize new media keys only; existing keys remain readable unchanged."""
import re
import unicodedata
from django.core.files.storage import FileSystemStorage
from django.core.files.utils import validate_file_name

_GREEK = dict(zip('αβγδεζηθικλμνξοπρστυφχψω', ['a','v','g','d','e','z','i','th','i','k','l','m','n','x','o','p','r','s','t','y','f','ch','ps','o']))
_GREEK['ς'] = 's'
_GREEK.update({k.upper(): v.capitalize() for k,v in list(_GREEK.items())})


def ascii_component(value):
    value = unicodedata.normalize('NFKD', str(value or ''))
    value = ''.join(_GREEK.get(c, c) for c in value if not unicodedata.combining(c))
    value = re.sub(r'[^A-Za-z0-9._-]+', '_', value)
    return re.sub(r'_+', '_', value).strip('._') or 'UNKNOWN'


def ascii_path(name):
    name = str(name).replace('\\', '/')
    validate_file_name(name, allow_relative_path=True)
    return '/'.join(ascii_component(part) for part in name.split('/'))


class AsciiUploadMixin:
    def get_available_name(self, name, max_length=None):
        return super().get_available_name(ascii_path(name), max_length=max_length)


class AsciiFileSystemStorage(AsciiUploadMixin, FileSystemStorage):
    pass


# Local development does not require the optional S3 dependencies.
try:
    from storages.backends.s3 import S3Storage
except ImportError:
    S3Storage = None

if S3Storage is not None:
    class AsciiS3Storage(AsciiUploadMixin, S3Storage):
        pass
