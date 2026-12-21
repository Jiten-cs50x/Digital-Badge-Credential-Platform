from pathlib import Path
from decimal import Decimal

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from registrations.models import Registration, Team, TeamMembership
from notifications.messages import queue_payment_review

from .models import EventPaymentConfig, Payment, PaymentAuditLog, PaymentSubmission


class PaymentObligationError(ValueError):
    """Raised when a payment obligation cannot be created for its owner."""


def _snapshot_qr(config, payment):
    """Copy the configured QR into payment-owned storage so later edits do not change it."""
    if not config.upi_qr:
        return

    config.upi_qr.open("rb")
    try:
        content = config.upi_qr.read()
    finally:
        config.upi_qr.close()

    suffix = Path(config.upi_qr.name).suffix or ".img"
    payment.upi_qr_snapshot.save(
        f"{payment.pk}{suffix}",
        ContentFile(content),
        save=False,
    )


def _create_obligation(*, config, actor, registration=None, team=None, amount, metadata=None):
    if bool(registration) == bool(team):
        raise PaymentObligationError("Exactly one registration or team is required.")

    lookup = {"registration": registration} if registration else {"team": team}
    existing = Payment.objects.filter(**lookup).first()
    if existing:
        return existing, False

    payment = Payment(
        **lookup,
        amount_due=amount,
        currency=config.currency,
        upi_id_snapshot=config.upi_id,
        instructions_snapshot=config.instructions,
    )
    _snapshot_qr(config, payment)
    payment.save()

    audit_metadata = {
        "amount_due": str(amount),
        "currency": config.currency,
        **(metadata or {}),
    }
    PaymentAuditLog.objects.create(
        payment=payment,
        actor=actor,
        action="PAYMENT_OBLIGATION_CREATED",
        notes="Payment obligation created from the event payment configuration.",
        metadata=audit_metadata,
    )
    return payment, True


@transaction.atomic
def create_individual_payment_obligation(registration, *, actor):
    """
    Create the immutable payment obligation for an individual registration.
    Free events (or events without a payment configuration) return None.
    """
    event = registration.event.__class__.objects.select_for_update().get(pk=registration.event_id)
    locked_registration = Registration.objects.select_for_update().select_related("event").get(
        pk=registration.pk
    )
    config = EventPaymentConfig.objects.select_for_update().filter(event=event).first()
    if not config or not config.is_paid:
        return None

    payment, _ = _create_obligation(
        config=config,
        actor=actor,
        registration=locked_registration,
        amount=config.fee_amount,
        metadata={"owner_type": "REGISTRATION", "fee_amount_snapshot": str(config.fee_amount)},
    )
    return payment


@transaction.atomic
def create_team_payment_obligation(team, *, actor):
    """
    Create one payment obligation for a submitted team.
    PER_PARTICIPANT multiplies the fee by accepted members; PER_TEAM is flat.
    """
    event = team.event.__class__.objects.select_for_update().get(pk=team.event_id)
    locked_team = Team.objects.select_for_update().get(pk=team.pk)
    config = EventPaymentConfig.objects.select_for_update().filter(event=event).first()
    if not config or not config.is_paid:
        return None

    if locked_team.status not in [Team.Status.PENDING, Team.Status.APPROVED]:
        raise PaymentObligationError("A team must be submitted before its payment can be created.")

    accepted_count = TeamMembership.objects.filter(
        team=locked_team,
        status=TeamMembership.Status.ACCEPTED,
    ).count()
    if accepted_count < event.min_team_size or accepted_count > event.max_team_size:
        raise PaymentObligationError("Accepted team membership is outside the event's configured size limits.")

    if config.team_pricing_mode == EventPaymentConfig.TeamPricingMode.PER_PARTICIPANT:
        amount = config.fee_amount * accepted_count
    elif config.team_pricing_mode == EventPaymentConfig.TeamPricingMode.PER_TEAM:
        amount = config.fee_amount
    else:
        raise PaymentObligationError("Unsupported team pricing mode.")

    payment, _ = _create_obligation(
        config=config,
        actor=actor,
        team=locked_team,
        amount=amount,
        metadata={
            "owner_type": "TEAM",
            "team_pricing_mode": config.team_pricing_mode,
            "accepted_member_count": accepted_count,
            "fee_amount_snapshot": str(config.fee_amount),
        },
    )
    return payment


class PaymentSubmissionError(ValueError):
    """Raised when payment evidence cannot be accepted."""


@transaction.atomic
def submit_payment_evidence(payment, *, actor, utr, amount_paid, transaction_date, payer_name, receipt):
    """Record a student/team-leader payment attempt without treating it as verified."""
    locked = Payment.objects.select_for_update(of=("self",)).select_related(
        "registration__student", "team__leader"
    ).get(pk=payment.pk)
    if locked.status not in [Payment.Status.PENDING, Payment.Status.REJECTED]:
        raise PaymentSubmissionError("This payment is not accepting new evidence.")
    if amount_paid != locked.amount_due:
        raise PaymentSubmissionError(
            f"Submitted amount must exactly match the amount due ({locked.amount_due} {locked.currency})."
        )
    if locked.submissions.filter(status=PaymentSubmission.Status.PENDING).exists():
        raise PaymentSubmissionError("A submission is already awaiting verification.")
    if locked.submissions.filter(status=PaymentSubmission.Status.VERIFIED).exists():
        raise PaymentSubmissionError("This payment has already been verified.")

    submission = PaymentSubmission.objects.create(
        payment=locked,
        utr=utr,
        amount_paid=amount_paid,
        transaction_date=transaction_date,
        payer_name=payer_name,
        receipt=receipt,
        submitted_by=actor,
    )
    previous_status = locked.status
    locked.status = Payment.Status.PENDING
    locked.save(update_fields=["status", "updated_at"])
    PaymentAuditLog.objects.create(
        payment=locked,
        submission=submission,
        actor=actor,
        action="PAYMENT_EVIDENCE_SUBMITTED",
        notes="Payment evidence submitted and is awaiting manual verification.",
        metadata={
            "utr": submission.utr,
            "amount_paid": str(amount_paid),
            "previous_payment_status": previous_status,
        },
    )
    return submission



class PaymentReviewError(ValueError):
    """Raised when a payment submission cannot be reviewed."""


@transaction.atomic
def review_payment_submission(submission, *, actor, decision, review_notes=""):
    """Atomically review one pending submission and update its payment obligation."""
    payment_id = PaymentSubmission.objects.only("payment_id").get(
        pk=submission.pk
    ).payment_id
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    locked_submission = PaymentSubmission.objects.select_for_update().get(
        pk=submission.pk, payment_id=payment_id
    )

    if locked_submission.status != PaymentSubmission.Status.PENDING:
        raise PaymentReviewError("Only pending payment submissions can be reviewed.")

    if decision not in [PaymentSubmission.Status.VERIFIED, PaymentSubmission.Status.REJECTED]:
        raise PaymentReviewError("Review decision must be VERIFIED or REJECTED.")

    review_notes = (review_notes or "").strip()
    if decision == PaymentSubmission.Status.REJECTED and not review_notes:
        raise PaymentReviewError("A rejection reason is required.")

    if decision == PaymentSubmission.Status.VERIFIED:
        if locked_submission.amount_paid != payment.amount_due:
            raise PaymentReviewError("Submitted amount no longer matches the payment amount due.")
        if payment.status == Payment.Status.VERIFIED:
            raise PaymentReviewError("This payment has already been verified.")

    now = timezone.now()
    locked_submission.status = decision
    locked_submission.reviewed_by = actor
    locked_submission.reviewed_at = now
    locked_submission.review_notes = review_notes
    locked_submission.save(update_fields=[
        "status", "reviewed_by", "reviewed_at", "review_notes"
    ])

    payment.status = (
        Payment.Status.VERIFIED
        if decision == PaymentSubmission.Status.VERIFIED
        else Payment.Status.REJECTED
    )
    payment.save(update_fields=["status", "updated_at"])

    PaymentAuditLog.objects.create(
        payment=payment,
        submission=locked_submission,
        actor=actor,
        action=(
            "PAYMENT_VERIFIED"
            if decision == PaymentSubmission.Status.VERIFIED
            else "PAYMENT_REJECTED"
        ),
        notes=review_notes,
        metadata={
            "utr": locked_submission.utr,
            "amount_paid": str(locked_submission.amount_paid),
            "review_decision": decision,
        },
    )
    queue_payment_review(locked_submission)
    return locked_submission


class PaymentReconciliationError(ValueError):
    """Raised when a participant change cannot safely reconcile its payment."""


@transaction.atomic
def reconcile_team_payment_obligation(team, *, actor, reason):
    """
    Recalculate a team's existing obligation using its original pricing snapshot.
    Any evidence for the previous amount is retained but marked SUPERSEDED.
    """
    event = team.event.__class__.objects.select_for_update().get(pk=team.event_id)
    locked_team = Team.objects.select_for_update().get(pk=team.pk)
    payment = Payment.objects.select_for_update().filter(team=locked_team).first()
    if not payment:
        if locked_team.status in [Team.Status.PENDING, Team.Status.APPROVED]:
            return create_team_payment_obligation(locked_team, actor=actor)
        return None

    creation_log = payment.audit_logs.filter(
        action="PAYMENT_OBLIGATION_CREATED"
    ).order_by("created_at").first()
    metadata = creation_log.metadata if creation_log else {}
    pricing_mode = metadata.get("team_pricing_mode")
    original_count = metadata.get("accepted_member_count")
    fee_snapshot = metadata.get("fee_amount_snapshot")

    if pricing_mode == EventPaymentConfig.TeamPricingMode.PER_TEAM:
        new_amount = payment.amount_due
    elif pricing_mode == EventPaymentConfig.TeamPricingMode.PER_PARTICIPANT:
        if fee_snapshot is not None:
            unit_fee = Decimal(str(fee_snapshot))
        elif original_count:
            unit_fee = payment.amount_due / Decimal(str(original_count))
            # Backfill the unit fee once for obligations created before fee snapshots
            # were added, so subsequent membership changes use the same original rate.
            if creation_log:
                metadata["fee_amount_snapshot"] = str(unit_fee)
                creation_log.metadata = metadata
                creation_log.save(update_fields=["metadata"])
        else:
            raise PaymentReconciliationError(
                "The original per-participant pricing snapshot is unavailable; manual reconciliation is required."
            )
        accepted_count = TeamMembership.objects.filter(
            team=locked_team, status=TeamMembership.Status.ACCEPTED
        ).count()
        new_amount = unit_fee * accepted_count
    else:
        raise PaymentReconciliationError(
            "The original team pricing mode is unavailable; manual reconciliation is required."
        )

    if new_amount <= 0:
        raise PaymentReconciliationError("A team payment obligation must remain positive.")
    if new_amount == payment.amount_due:
        PaymentAuditLog.objects.create(
            payment=payment,
            actor=actor,
            action="PAYMENT_TEAM_MEMBERSHIP_RECONCILED",
            notes=reason,
            metadata={
                "amount_due": str(payment.amount_due),
                "pricing_mode": pricing_mode,
                "amount_changed": False,
            },
        )
        return payment

    if payment.status in [Payment.Status.REFUND_PENDING, Payment.Status.REFUNDED]:
        raise PaymentReconciliationError(
            "A payment undergoing or completing a refund cannot be adjusted automatically."
        )

    old_amount = payment.amount_due
    now = timezone.now()
    old_submissions = list(
        payment.submissions.select_for_update().filter(
            status__in=[
                PaymentSubmission.Status.PENDING,
                PaymentSubmission.Status.VERIFIED,
            ]
        )
    )
    for submission in old_submissions:
        submission.status = PaymentSubmission.Status.SUPERSEDED
        submission.reviewed_by = actor
        submission.reviewed_at = now
        submission.review_notes = (
            f"Superseded because the team payment obligation changed from "
            f"{old_amount} to {new_amount}. {reason}"
        ).strip()
        submission.save(update_fields=[
            "status", "reviewed_by", "reviewed_at", "review_notes"
        ])
        PaymentAuditLog.objects.create(
            payment=payment,
            submission=submission,
            actor=actor,
            action="PAYMENT_SUBMISSION_SUPERSEDED",
            notes=submission.review_notes,
            metadata={"old_amount_due": str(old_amount), "new_amount_due": str(new_amount)},
        )

    payment.amount_due = new_amount
    payment.status = Payment.Status.PENDING
    payment.save(update_fields=["amount_due", "status", "updated_at"])
    PaymentAuditLog.objects.create(
        payment=payment,
        actor=actor,
        action="PAYMENT_AMOUNT_ADJUSTED",
        notes=reason,
        metadata={
            "old_amount_due": str(old_amount),
            "new_amount_due": str(new_amount),
            "pricing_mode": pricing_mode,
        },
    )
    return payment


@transaction.atomic
def transfer_individual_payment_obligation(original_registration, replacement_registration, *, actor, reason):
    """Transfer an existing individual payment to its substitute without losing history."""
    payment = Payment.objects.select_for_update().filter(
        registration=original_registration
    ).first()
    if not payment:
        return None
    if original_registration.event_id != replacement_registration.event_id:
        raise PaymentReconciliationError("Replacement registration must belong to the same event.")

    payment.registration = replacement_registration
    payment.save(update_fields=["registration", "updated_at"])
    PaymentAuditLog.objects.create(
        payment=payment,
        actor=actor,
        action="PAYMENT_OWNER_SUBSTITUTED",
        notes=reason,
        metadata={
            "previous_registration_id": str(original_registration.pk),
            "replacement_registration_id": str(replacement_registration.pk),
        },
    )
    return payment
