from badges.models import BadgeAward, Credential
from notifications.messages import queue_credential_issued


def build_credential_snapshot(award, issued_at):
    """Freeze the public achievement details at the moment of issuance."""
    student_name = award.student.get_full_name().strip() or "Student"
    template = award.event_badge.badge_template

    return {
        "student_name": student_name,
        "badge_name": template.name,
        "award_category": award.get_category_display(),
        "badge_description": template.description,
        "badge_image_url": template.image_url,
        "event_title": award.event_badge.event.title,
        "issued_at": issued_at.isoformat(),
    }


def issue_credential(award, issued_at, issued_by=None, issuance_method=Credential.IssuanceMethod.AWARD, replaces=None, replacement_reason=""):
    """Create one credential for an already-approved award and record its issuer."""
    if award.status != BadgeAward.Status.APPROVED:
        raise ValueError("Only approved badge awards can receive credentials.")

    snapshot = build_credential_snapshot(award, issued_at)
    credential = Credential.objects.create(
        badge_award=award,
        snapshot=snapshot,
        issued_at=issued_at,
        issued_by=issued_by,
        issuance_method=issuance_method,
        replaces=replaces,
        replacement_reason=replacement_reason,
    )
    queue_credential_issued(credential)
    return credential


from io import BytesIO

import qrcode
from PIL import Image, ImageDraw, ImageFont, ImageOps


DEFAULT_CERTIFICATE_POSITIONS = {
    "student_name": {"x": 50, "y": 48, "font_size": 42, "align": "center", "color": "#202020"},
    "event_title": {"x": 50, "y": 62, "font_size": 24, "align": "center", "color": "#202020"},
    "badge_name": {"x": 50, "y": 70, "font_size": 22, "align": "center", "color": "#202020"},
    "award_category": {"x": 50, "y": 76, "font_size": 18, "align": "center", "color": "#303030"},
    "issued_at": {"x": 50, "y": 82, "font_size": 16, "align": "center", "color": "#404040"},
    "credential_id": {"x": 50, "y": 90, "font_size": 10, "align": "center", "color": "#404040"},
}
DEFAULT_QR_POSITION = {"x": 90, "y": 84, "size": 120}


def build_certificate_values(credential):
    """Return the immutable values printed on an issued credential."""
    snapshot = credential.snapshot
    return {
        "student_name": snapshot.get("student_name", "Student"),
        "event_title": snapshot.get("event_title", ""),
        "badge_name": snapshot.get("badge_name", ""),
        "award_category": snapshot.get("award_category", ""),
        "issued_at": credential.issued_at.strftime("%d %B %Y"),
        "credential_id": str(credential.public_id),
    }


def render_certificate_pdf(template, values, verification_url=None):
    """Render supplied values and an optional verification QR over certificate artwork."""
    template.background_image.open("rb")
    try:
        with Image.open(template.background_image) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
    finally:
        template.background_image.close()

    positions = {
        field: {**config, **template.field_positions.get(field, {})}
        for field, config in DEFAULT_CERTIFICATE_POSITIONS.items()
    }
    for field_name, config in template.field_positions.items():
        if field_name != "qr_code":
            positions[field_name] = {**positions.get(field_name, {}), **config}

    draw = ImageDraw.Draw(image)
    for field_name, value in values.items():
        config = positions.get(field_name)
        if config is None:
            continue
        x = int(image.width * config["x"] / 100)
        y = int(image.height * config["y"] / 100)
        font_size = config.get("font_size", 24)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", font_size)
        except OSError:
            font = ImageFont.load_default()
        align = config.get("align", "center")
        draw.text(
            (x, y),
            str(value),
            fill=config.get("color", "#000000"),
            font=font,
            anchor={"left": "lm", "center": "mm", "right": "rm"}[align],
        )

    if verification_url:
        qr_config = {**DEFAULT_QR_POSITION, **template.field_positions.get("qr_code", {})}
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(verification_url)
        qr.make(fit=True)
        qr_image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        qr_size = qr_config.get("size", DEFAULT_QR_POSITION["size"])
        qr_image = qr_image.resize((qr_size, qr_size), Image.Resampling.LANCZOS)
        center_x = int(image.width * qr_config["x"] / 100)
        center_y = int(image.height * qr_config["y"] / 100)
        image.paste(qr_image, (center_x - qr_size // 2, center_y - qr_size // 2))

    output = BytesIO()
    image.save(output, format="PDF", resolution=150.0)
    return output.getvalue()


def render_credential_certificate_pdf(credential, verification_url):
    """Render an issued credential with a QR code pointing to public verification."""
    template = credential.badge_award.event_badge.certificate_template
    if template is None:
        raise ValueError("No certificate template is assigned to this event badge.")
    return render_certificate_pdf(
        template,
        build_certificate_values(credential),
        verification_url=verification_url,
    )



def render_organisation_role_credential_pdf(credential, verification_url):
    """Render an organisation role credential using its selected organisation design."""
    template = credential.certificate_template
    if template is None:
        raise ValueError("No organisation certificate template is assigned.")
    snapshot = credential.snapshot
    values = {
        "recipient_name": snapshot.get("recipient", "Credential holder"),
        "role_title": snapshot.get("role_title", ""),
        "organisation_name": snapshot.get("organisation", ""),
        "institution": snapshot.get("institution", ""),
        "tenure_start": snapshot.get("tenure_start", ""),
        "tenure_end": snapshot.get("tenure_end", "Present"),
        "issued_at": credential.issued_at.strftime("%d %B %Y"),
        "credential_id": str(credential.public_id),
    }
    return render_certificate_pdf(template, values, verification_url=verification_url)
