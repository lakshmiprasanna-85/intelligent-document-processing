"""Private file storage: uploads live outside any web-served folder and have no public URL."""
import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivateFileSystemStorage(FileSystemStorage):
    """
    Stores files under settings.PRIVATE_STORAGE_ROOT.

    The location is read from settings on every use (so tests can point it at a temporary
    folder) and `base_url` is None, so `file.url` raises instead of producing a public link.
    Files are only ever returned through a permission-checked view.
    """

    @property
    def base_location(self):
        return str(settings.PRIVATE_STORAGE_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        return None


def get_private_storage():
    return PrivateFileSystemStorage()
