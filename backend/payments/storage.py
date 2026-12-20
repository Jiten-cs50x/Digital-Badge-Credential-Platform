from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivatePaymentStorage(FileSystemStorage):
    """Payment evidence storage outside the public MEDIA_ROOT."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("location", settings.PRIVATE_MEDIA_ROOT)
        kwargs.setdefault("base_url", None)
        super().__init__(*args, **kwargs)

    def url(self, name):
        """Never expose payment evidence through a public storage URL."""
        raise ValueError("Private payment files do not have public URLs.")


private_payment_storage = PrivatePaymentStorage()
