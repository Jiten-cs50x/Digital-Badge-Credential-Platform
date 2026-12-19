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
