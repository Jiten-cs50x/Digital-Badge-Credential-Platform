from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework import serializers

from badges.serializers import CertificateTemplateSerializer
from config.upload_validation import validate_image_upload, validate_pdf_upload
from payments.serializers import PaymentSubmissionCreateSerializer


def image_bytes(image_format="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (8, 8), color="white").save(buffer, format=image_format)
    return buffer.getvalue()


def test_payment_receipt_accepts_real_png_even_with_untrusted_mime_type():
    upload = SimpleUploadedFile(
        "receipt.png", image_bytes("PNG"), content_type="application/octet-stream"
    )
    serializer = PaymentSubmissionCreateSerializer()
    assert serializer.validate_receipt(upload).name == "receipt.png"


def test_payment_receipt_rejects_fake_png_with_valid_extension():
    upload = SimpleUploadedFile(
        "receipt.png", b"this is not an image", content_type="image/png"
    )
    serializer = PaymentSubmissionCreateSerializer()
    with pytest.raises(serializers.ValidationError):
        serializer.validate_receipt(upload)


def test_payment_receipt_rejects_image_extension_mismatch():
    upload = SimpleUploadedFile(
        "receipt.jpg", image_bytes("PNG"), content_type="image/jpeg"
    )
    serializer = PaymentSubmissionCreateSerializer()
    with pytest.raises(serializers.ValidationError):
        serializer.validate_receipt(upload)


def test_payment_receipt_rejects_oversized_upload():
    upload = SimpleUploadedFile(
        "receipt.png",
        b"x" * (5 * 1024 * 1024 + 1),
        content_type="image/png",
    )
    serializer = PaymentSubmissionCreateSerializer()
    with pytest.raises(serializers.ValidationError):
        serializer.validate_receipt(upload)


def test_certificate_background_uses_actual_image_decoder():
    valid = SimpleUploadedFile(
        "certificate.jpg", image_bytes("JPEG"), content_type="text/plain"
    )
    serializer = CertificateTemplateSerializer()
    assert serializer.validate_background_image(valid).name == "certificate.jpg"

    fake = SimpleUploadedFile(
        "certificate.png", b"not an image", content_type="image/png"
    )
    with pytest.raises(serializers.ValidationError):
        serializer.validate_background_image(fake)


def test_pdf_receipt_requires_pdf_header_and_eof_marker():
    valid = SimpleUploadedFile(
        "receipt.pdf",
        b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF",
        content_type="application/pdf",
    )
    assert validate_pdf_upload(
        valid, max_size=5 * 1024 * 1024, label="Receipt"
    ).name == "receipt.pdf"

    invalid = SimpleUploadedFile(
        "receipt.pdf", b"%PDF-1.4 but truncated", content_type="application/pdf"
    )
    with pytest.raises(serializers.ValidationError):
        validate_pdf_upload(
            invalid, max_size=5 * 1024 * 1024, label="Receipt"
        )


def test_image_validator_rewinds_upload_after_validation():
    upload = SimpleUploadedFile("badge.png", image_bytes("PNG"), content_type="image/png")
    validate_image_upload(
        upload,
        allowed_formats={"PNG"},
        max_size=1024 * 1024,
        label="Badge image",
    )
    assert upload.tell() == 0
