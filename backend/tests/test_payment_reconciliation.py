from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from events.models import Event
from payments.models import EventPaymentConfig, Payment, PaymentAuditLog, PaymentSubmission
from payments.services import create_team_payment_obligation
from registrations.models import Registration, Team, TeamMembership

User = get_user_model()


@pytest.fixture
def reconciliation_setup(db):
    now = timezone.now()
    admin = User.objects.create_user(
        email="reconcile-admin@example.com",
        password="test-password-123",
        role=User.Role.ADMIN,
    )
    accounts = User.objects.create_user(
        email="reconcile-accounts@example.com",
        password="test-password-123",
        role=User.Role.ACCOUNTS,
    )
    leader = User.objects.create_user(email="reconcile-leader@example.com", password="test-password-123")
    member = User.objects.create_user(email="reconcile-member@example.com", password="test-password-123")
    replacement = User.objects.create_user(email="reconcile-replacement@example.com", password="test-password-123")
    solo = User.objects.create_user(email="reconcile-solo@example.com", password="test-password-123")
    event = Event.objects.create(
        title="Payment Reconciliation Event",
        description="Payment reconciliation tests",
        venue="Campus",
        starts_at=now + timedelta(days=10),
        ends_at=now + timedelta(days=10, hours=2),
        registration_opens_at=now - timedelta(days=1),
        registration_closes_at=now + timedelta(days=8),
        capacity=10,
        status=Event.Status.PUBLISHED,
        created_by=admin,
        team_registration_enabled=True,
        min_team_size=2,
        max_team_size=3,
    )
    config = EventPaymentConfig.objects.create(
        event=event,
        is_paid=True,
        fee_amount=Decimal("250.00"),
        team_pricing_mode=EventPaymentConfig.TeamPricingMode.PER_PARTICIPANT,
    )
    team = Team.objects.create(
        event=event,
        name="Reconciliation Team",
        leader=leader,
        status=Team.Status.APPROVED,
        reviewed_by=admin,
        reviewed_at=now,
    )
    leader_membership = TeamMembership.objects.create(
        team=team,
        student=leader,
        role=TeamMembership.Role.LEADER,
        status=TeamMembership.Status.ACCEPTED,
        invited_by=leader,
    )
    member_membership = TeamMembership.objects.create(
        team=team,
        student=member,
        role=TeamMembership.Role.MEMBER,
        status=TeamMembership.Status.ACCEPTED,
        invited_by=leader,
    )
    leader_registration = Registration.objects.create(
        event=event, student=leader, status=Registration.Status.APPROVED,
        reviewed_by=admin, reviewed_at=now,
    )
    member_registration = Registration.objects.create(
        event=event, student=member, status=Registration.Status.APPROVED,
        reviewed_by=admin, reviewed_at=now,
    )
    client = APIClient()
    client.force_authenticate(admin)
    return {
        "admin": admin,
        "accounts": accounts,
        "leader": leader,
        "member": member,
        "replacement": replacement,
        "solo": solo,
        "event": event,
        "config": config,
        "team": team,
        "leader_membership": leader_membership,
        "member_membership": member_membership,
        "leader_registration": leader_registration,
        "member_registration": member_registration,
        "client": client,
    }


def add_verified_submission(payment, student, accounts):
    submission = PaymentSubmission.objects.create(
        payment=payment,
        utr=f"RECONCILE{uuid4().hex}",
        amount_paid=payment.amount_due,
        transaction_date=timezone.localdate(),
        payer_name="College Participant",
        receipt=SimpleUploadedFile(
            "reconcile-receipt.png",
            b"\x89PNG\r\n\x1a\n" + b"payment-reconciliation-test",
            content_type="image/png",
        ),
        submitted_by=student,
        status=PaymentSubmission.Status.VERIFIED,
        reviewed_by=accounts,
        reviewed_at=timezone.now(),
        review_notes="Matched against college bank statement.",
    )
    payment.status = Payment.Status.VERIFIED
    payment.save(update_fields=["status"])
    return submission


@pytest.mark.django_db
def test_adding_team_member_adjusts_per_participant_payment_and_supersedes_old_evidence(
    reconciliation_setup,
):
    setup = reconciliation_setup
    payment = create_team_payment_obligation(setup["team"], actor=setup["admin"])
    assert payment.amount_due == Decimal("500.00")
    old_submission = add_verified_submission(payment, setup["leader"], setup["accounts"])
    # Existing obligations must retain their original fee and pricing mode.
    setup["config"].fee_amount = Decimal("999.00")
    setup["config"].team_pricing_mode = EventPaymentConfig.TeamPricingMode.PER_TEAM
    setup["config"].save(update_fields=["fee_amount", "team_pricing_mode"])

    response = setup["client"].post(
        reverse("team-add-member", kwargs={"pk": setup["team"].pk}),
        {
            "student_id": setup["replacement"].pk,
            "reason": "Additional participant approved by event admin.",
        },
        format="json",
    )

    assert response.status_code == 201
    payment.refresh_from_db()
    old_submission.refresh_from_db()
    assert payment.amount_due == Decimal("750.00")
    assert payment.status == Payment.Status.PENDING
    assert old_submission.status == PaymentSubmission.Status.SUPERSEDED
    assert old_submission.reviewed_by == setup["admin"]
    assert old_submission.reviewed_at is not None
    added_registration = Registration.objects.get(
        event=setup["event"], student=setup["replacement"]
    )
    assert added_registration.status == Registration.Status.PENDING
    assert PaymentAuditLog.objects.filter(
        payment=payment, action="PAYMENT_AMOUNT_ADJUSTED"
    ).exists()
    assert PaymentAuditLog.objects.filter(
        payment=payment, action="PAYMENT_SUBMISSION_SUPERSEDED",
        submission=old_submission,
    ).exists()

    # After Accounts verifies the adjusted amount, the added member can be approved.
    add_verified_submission(payment, setup["leader"], setup["accounts"])
    approval = setup["client"].post(
        reverse("registration-review", kwargs={"pk": added_registration.pk}),
        {"status": "APPROVED", "review_notes": "Adjusted team payment verified."},
        format="json",
    )
    assert approval.status_code == 200
    added_registration.refresh_from_db()
    assert added_registration.status == Registration.Status.APPROVED


@pytest.mark.django_db
def test_team_substitution_keeps_verified_payment_when_member_count_is_unchanged(
    reconciliation_setup,
):
    setup = reconciliation_setup
    payment = create_team_payment_obligation(setup["team"], actor=setup["admin"])
    submission = add_verified_submission(payment, setup["leader"], setup["accounts"])

    response = setup["client"].post(
        reverse("team-substitute-member", kwargs={"pk": setup["team"].pk}),
        {
            "original_membership_id": setup["member_membership"].pk,
            "student_id": setup["replacement"].pk,
            "reason": "Original member unavailable on event day.",
        },
        format="json",
    )

    assert response.status_code == 201
    payment.refresh_from_db()
    submission.refresh_from_db()
    assert payment.amount_due == Decimal("500.00")
    assert payment.status == Payment.Status.VERIFIED
    assert submission.status == PaymentSubmission.Status.VERIFIED
    assert PaymentAuditLog.objects.filter(
        payment=payment, action="PAYMENT_TEAM_MEMBERSHIP_RECONCILED"
    ).exists()


@pytest.mark.django_db
def test_individual_substitution_transfers_existing_payment_obligation(reconciliation_setup):
    setup = reconciliation_setup
    original = Registration.objects.create(
        event=setup["event"], student=setup["solo"], status=Registration.Status.PENDING
    )
    payment = Payment.objects.create(
        registration=original,
        amount_due=Decimal("250.00"),
        status=Payment.Status.VERIFIED,
    )

    response = setup["client"].post(
        reverse("registration-substitute", kwargs={"pk": original.pk}),
        {
            "student_id": setup["replacement"].pk,
            "reason": "Registered participant cannot attend.",
        },
        format="json",
    )

    assert response.status_code == 201
    replacement = Registration.objects.get(
        event=setup["event"], student=setup["replacement"]
    )
    payment.refresh_from_db()
    assert payment.registration_id == replacement.pk
    assert not Payment.objects.filter(registration=original).exists()
    assert payment.status == Payment.Status.VERIFIED
    assert PaymentAuditLog.objects.filter(
        payment=payment, action="PAYMENT_OWNER_SUBSTITUTED"
    ).exists()


@pytest.mark.django_db
def test_per_team_pricing_does_not_change_when_member_is_added(reconciliation_setup):
    setup = reconciliation_setup
    setup["config"].team_pricing_mode = EventPaymentConfig.TeamPricingMode.PER_TEAM
    setup["config"].save(update_fields=["team_pricing_mode"])
    payment = create_team_payment_obligation(setup["team"], actor=setup["admin"])
    submission = add_verified_submission(payment, setup["leader"], setup["accounts"])

    response = setup["client"].post(
        reverse("team-add-member", kwargs={"pk": setup["team"].pk}),
        {
            "student_id": setup["replacement"].pk,
            "reason": "Additional member under flat team pricing.",
        },
        format="json",
    )

    assert response.status_code == 201
    payment.refresh_from_db()
    submission.refresh_from_db()
    assert payment.amount_due == Decimal("250.00")
    assert payment.status == Payment.Status.VERIFIED
    assert submission.status == PaymentSubmission.Status.VERIFIED
    added_registration = Registration.objects.get(
        event=setup["event"], student=setup["replacement"]
    )
    assert added_registration.status == Registration.Status.APPROVED


@pytest.mark.django_db
def test_paid_individual_substitution_creates_obligation_and_waits_for_verification(
    reconciliation_setup,
):
    setup = reconciliation_setup
    original = Registration.objects.create(
        event=setup["event"], student=setup["solo"], status=Registration.Status.APPROVED
    )

    response = setup["client"].post(
        reverse("registration-substitute", kwargs={"pk": original.pk}),
        {
            "student_id": setup["replacement"].pk,
            "reason": "Replacement for an approved paid participant.",
        },
        format="json",
    )

    assert response.status_code == 201
    replacement = Registration.objects.get(
        event=setup["event"], student=setup["replacement"]
    )
    payment = Payment.objects.get(registration=replacement)
    assert payment.amount_due == Decimal("250.00")
    assert payment.status == Payment.Status.PENDING
    assert replacement.status == Registration.Status.PENDING
