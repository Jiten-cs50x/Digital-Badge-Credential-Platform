from .services import enqueue_email


def queue_registration_status(registration):
    event = registration.event
    label = registration.get_status_display()
    return enqueue_email(
        registration.student.email,
        f"Registration update: {event.title}",
        (
            f"Hello {registration.student.first_name or 'there'},\n\n"
            f"Your registration for {event.title} is now {label}.\n"
            f"Review notes: {registration.review_notes or 'No additional notes.'}\n\n"
            "Sign in to your Digital Credentials account for details."
        ),
        dedupe_key=f"registration-status:{registration.pk}:{registration.status}:{registration.reviewed_at or registration.updated_at}",
    )


def queue_team_invitation(membership):
    team = membership.team
    event = team.event
    return enqueue_email(
        membership.student.email,
        f"Team invitation: {team.name}",
        (
            f"Hello {membership.student.first_name or 'there'},\n\n"
            f"{team.leader.get_full_name() or team.leader.email} invited you to join "
            f"the team {team.name} for {event.title}.\n"
            "Sign in to your account to accept or decline the invitation."
        ),
        dedupe_key=f"team-invitation:{membership.pk}",
    )


def queue_team_status(team):
    label = team.get_status_display()
    queued = []
    for membership in team.memberships.filter(status="ACCEPTED").select_related("student"):
        queued.append(enqueue_email(
            membership.student.email,
            f"Team registration update: {team.name}",
            (
                f"Hello {membership.student.first_name or 'there'},\n\n"
                f"Your team {team.name} for {team.event.title} is now {label}.\n"
                f"Review notes: {team.review_notes or 'No additional notes.'}"
            ),
            dedupe_key=f"team-status:{team.pk}:{membership.student_id}:{team.status}:{team.reviewed_at}",
        ))
    return queued


def queue_payment_review(submission):
    payment = submission.payment
    if payment.registration_id:
        recipients = [payment.registration.student]
    else:
        recipients = list(
            payment.team.memberships.filter(status="ACCEPTED")
            .select_related("student").values_list("student", flat=True)
        )
        from accounts.models import User
        recipients = list(User.objects.filter(pk__in=recipients))

    queued = []
    for user in recipients:
        decision = submission.get_status_display()
        queued.append(enqueue_email(
            user.email,
            f"Payment {decision.lower()}: {submission.payment_id}",
            (
                f"Hello {user.first_name or 'there'},\n\n"
                f"Your payment evidence was {decision.lower()}.\n"
                f"Review notes: {submission.review_notes or 'No additional notes.'}\n"
                f"Amount: {payment.amount_due} {payment.currency}\n\n"
                "Sign in to your account to view the payment status."
            ),
            dedupe_key=f"payment-review:{submission.pk}:{user.pk}:{submission.status}:{submission.reviewed_at}",
        ))
    return queued


def queue_credential_issued(credential):
    award = credential.badge_award
    event = award.event_badge.event
    return enqueue_email(
        award.student.email,
        f"Digital credential issued: {award.event_badge.badge_template.name}",
        (
            f"Hello {award.student.first_name or 'there'},\n\n"
            f"A digital credential for {award.event_badge.badge_template.name} "
            f"has been issued to you for {event.title}.\n"
            f"Credential reference: {credential.public_id}\n"
            "Sign in to your account to view and download your certificate."
        ),
        dedupe_key=f"credential-issued:{credential.pk}",
    )


def queue_credential_revoked(credential):
    award = credential.badge_award
    return enqueue_email(
        award.student.email,
        f"Digital credential status update: {award.event_badge.badge_template.name}",
        (
            f"Hello {award.student.first_name or 'there'},\n\n"
            f"Your credential {credential.public_id} for "
            f"{award.event_badge.event.title} has been revoked.\n"
            f"Reason: {credential.revocation_reason}"
        ),
        dedupe_key=f"credential-revoked:{credential.pk}",
    )
