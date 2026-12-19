from badges.models import BadgeAward, Credential


def build_credential_snapshot(award, issued_at):
    """Freeze the public achievement details at the moment of issuance."""
    student_name = award.student.get_full_name().strip() or "Student"
    template = award.event_badge.badge_template

    return {
        "student_name": student_name,
        "badge_name": template.name,
        "badge_description": template.description,
        "badge_image_url": template.image_url,
        "event_title": award.event_badge.event.title,
        "issued_at": issued_at.isoformat(),
    }


def issue_credential(award, issued_at):
    """Create one credential for an already-approved award."""
    if award.status != BadgeAward.Status.APPROVED:
        raise ValueError("Only approved badge awards can receive credentials.")

    snapshot = build_credential_snapshot(award, issued_at)
    return Credential.objects.create(
        badge_award=award,
        snapshot=snapshot,
        issued_at=issued_at,
    )


from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps


DEFAULT_CERTIFICATE_POSITIONS = {
    "student_name": {"x": 50, "y": 48, "font_size": 42, "align": "center", "color": "#202020"},
    "event_title": {"x": 50, "y": 62, "font_size": 24, "align": "center", "color": "#202020"},
    "badge_name": {"x": 50, "y": 70, "font_size": 22, "align": "center", "color": "#202020"},
    "issued_at": {"x": 50, "y": 82, "font_size": 16, "align": "center", "color": "#404040"},
    "credential_id": {"x": 50, "y": 90, "font_size": 10, "align": "center", "color": "#404040"},
}


def render_certificate_pdf(credential):
    """Render a student's credential values over its event's uploaded certificate artwork."""
    event_badge = credential.badge_award.event_badge
    template = event_badge.certificate_template
    if template is None:
        raise ValueError("No certificate template is assigned to this event badge.")

    template.background_image.open("rb")
    try:
        with Image.open(template.background_image) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
    finally:
        template.background_image.close()

    snapshot = credential.snapshot
    values = {
        "student_name": snapshot.get("student_name", "Student"),
        "event_title": snapshot.get("event_title", ""),
        "badge_name": snapshot.get("badge_name", ""),
        "issued_at": credential.issued_at.strftime("%d %B %Y"),
        "credential_id": str(credential.public_id),
    }
    positions = {**DEFAULT_CERTIFICATE_POSITIONS, **template.field_positions}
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

    output = BytesIO()
    image.save(output, format="PDF", resolution=150.0)
    return output.getvalue()
