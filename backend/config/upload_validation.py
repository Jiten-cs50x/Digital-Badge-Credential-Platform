from pathlib import Path

from PIL import Image, UnidentifiedImageError
from rest_framework import serializers


IMAGE_EXTENSIONS = {
    "PNG": {".png"},
    "JPEG": {".jpg", ".jpeg"},
}
IMAGE_MIME_TYPES = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
}


def validate_image_upload(uploaded, *, allowed_formats, max_size, label):
    """Validate an uploaded image by decoding its contents, not trusting its MIME type."""
    if uploaded.size > max_size:
        raise serializers.ValidationError(
            f"{label} must be {max_size // (1024 * 1024)} MB or smaller."
        )

    extension = Path(uploaded.name).suffix.lower()
    allowed_extensions = {
        ext for image_format in allowed_formats
        for ext in IMAGE_EXTENSIONS[image_format]
    }
    if extension not in allowed_extensions:
        raise serializers.ValidationError(
            f"{label} must use a supported image extension."
        )

    try:
        uploaded.seek(0)
        with Image.open(uploaded) as image:
            actual_format = image.format
            if actual_format not in allowed_formats:
                raise serializers.ValidationError(
                    f"{label} contents must be a supported image format."
                )
            image.verify()

        uploaded.seek(0)
        with Image.open(uploaded) as image:
            width, height = image.size
            if width < 1 or height < 1 or width > 20000 or height > 20000:
                raise serializers.ValidationError(
                    f"{label} dimensions are outside the permitted range."
                )
            if width * height > 40_000_000:
                raise serializers.ValidationError(
                    f"{label} contains too many pixels."
                )
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise serializers.ValidationError(
            f"{label} is not a valid, readable image."
        )
    finally:
        uploaded.seek(0)

    expected_extensions = IMAGE_EXTENSIONS[actual_format]
    if extension not in expected_extensions:
        raise serializers.ValidationError(
            f"{label} extension does not match its actual image format."
        )

    return uploaded


def validate_pdf_upload(uploaded, *, max_size, label):
    """Perform conservative structural checks on an uploaded PDF."""
    if uploaded.size > max_size:
        raise serializers.ValidationError(
            f"{label} must be {max_size // (1024 * 1024)} MB or smaller."
        )
    if Path(uploaded.name).suffix.lower() != ".pdf":
        raise serializers.ValidationError(f"{label} must have a .pdf extension.")

    uploaded.seek(0)
    header = uploaded.read(8)
    uploaded.seek(max(0, uploaded.size - 1024))
    trailer = uploaded.read()
    uploaded.seek(0)

    if not header.startswith(b"%PDF-") or b"%%EOF" not in trailer:
        raise serializers.ValidationError(
            f"{label} does not appear to be a valid PDF file."
        )
    return uploaded
