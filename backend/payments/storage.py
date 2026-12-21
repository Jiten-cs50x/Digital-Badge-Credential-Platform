from django.conf import settings
from django.core.files.storage import FileSystemStorage


if settings.USE_OBJECT_STORAGE:
    from storages.backends.s3 import S3Storage

    class PrivatePaymentStorage(S3Storage):
        """Private R2 bucket storage; receipt access is mediated by the API."""

        def __init__(self, *args, **kwargs):
            kwargs.setdefault("bucket_name", settings.AWS_PRIVATE_STORAGE_BUCKET_NAME)
            kwargs.setdefault("location", "payment-receipts")
            kwargs.setdefault("default_acl", None)
            kwargs.setdefault("querystring_auth", True)
            kwargs.setdefault("file_overwrite", False)
            super().__init__(*args, **kwargs)

        def url(self, name):
            raise ValueError("Private payment files do not have public URLs.")

else:
    class PrivatePaymentStorage(FileSystemStorage):
        """Local payment evidence storage outside the public MEDIA_ROOT."""

        def __init__(self, *args, **kwargs):
            kwargs.setdefault("location", settings.PRIVATE_MEDIA_ROOT)
            kwargs.setdefault("base_url", None)
            super().__init__(*args, **kwargs)

        def url(self, name):
            raise ValueError("Private payment files do not have public URLs.")


private_payment_storage = PrivatePaymentStorage()
