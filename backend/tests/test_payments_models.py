from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from events.models import Event
from payments.models import (
    EventPaymentConfig,
    Payment,
    PaymentAuditLog,
    PaymentSubmission,
)
from registrations.models import Registration, Team

User = get_user_model()


@pytest.fixture
def payment_event(db):
    admin = User.objects.create_user(
        email="payment-admin@example.com",
        password="test-password-123",
        role=User.Role.ADMIN,
    )
    now = timezone.now()
    return Event.objects.create(
        title="Payment Test Event",
        description="Test event for payment model tests.",
        venue="Campus",
        starts_at=now + timedelta(days=10),
        ends_at=now + timedelta(days=10, hours=2),
        registration_opens_at=now + timedelta(days=1),
        registration_closes_at=now + timedelta(days=8),
        created_by=admin,
        team_registration_enabled=True,
        min_team_size=1,
        max_team_size=5,
    )


@pytest.fixture
def payment_student(db):
    return User.objects.create_user(
        email="payment-student@example.com",
        password="test-password-123",
    )


@pytest.fixture
def individual_payment(payment_event, payment_student):
    registration = Registration.objects.create(
        event=payment_event,
        student=payment_student,
    )
    return Payment.objects.create(
        registration=registration,
        amount_due=Decimal("250.00"),
        upi_id_snapshot="college@upi",
        instructions_snapshot="Pay using the college UPI ID.",
    )


@pytest.fixture
def team_payment(payment_event, payment_student):
    team = Team.objects.create(
        event=payment_event,
        name="Payment Test Team",
        leader=payment_student,
    )
    return Payment.objects.create(
        team=team,
        amount_due=Decimal("500.00"),
    )


def receipt_file():
    return SimpleUploadedFile(
        "receipt.png",
        b"fake-image-content",
        content_type="image/png",
    )


@pytest.mark.django_db
def test_paid_event_payment_config_accepts_positive_fee(payment_event):
    config = EventPaymentConfig(
        event=payment_event,
        is_paid=True,
        fee_amount=Decimal("250.00"),
        upi_id="college@upi",
    )

    config.full_clean()
    config.save()

    assert payment_event.payment_config.fee_amount == Decimal("250.00")


@pytest.mark.django_db
def test_free_event_payment_config_requires_zero_fee(payment_event):
    config = EventPaymentConfig(
        event=payment_event,
        is_paid=False,
        fee_amount=Decimal("100.00"),
    )

    with pytest.raises(ValidationError) as exc:
        config.full_clean()

    assert "fee_amount" in exc.value.message_dict


@pytest.mark.django_db
def test_payment_must_belong_to_exactly_one_registration_or_team(
    payment_event,
    payment_student,
):
    registration = Registration.objects.create(
        event=payment_event,
        student=payment_student,
    )
    team = Team.objects.create(
        event=payment_event,
        name="Dual Owner Team",
        leader=payment_student,
    )

    with pytest.raises(ValidationError):
        Payment(
            registration=registration,
            team=team,
            amount_due=Decimal("100.00"),
        ).full_clean()

    with pytest.raises(IntegrityError), transaction.atomic():
        Payment.objects.create(amount_due=Decimal("100.00"))


@pytest.mark.django_db
def test_payment_submission_normalizes_utr_and_stores_evidence(
    individual_payment,
    payment_student,
):
    submission = PaymentSubmission.objects.create(
        payment=individual_payment,
        utr="  abcd1234xy  ",
        amount_paid=Decimal("250.00"),
        transaction_date=timezone.localdate(),
        payer_name="Student Name",
        receipt=receipt_file(),
        submitted_by=payment_student,
    )

    assert submission.utr == "ABCD1234XY"
    assert submission.status == PaymentSubmission.Status.PENDING
    assert submission.receipt.name.startswith("payment_receipts/")


@pytest.mark.django_db
def test_utr_is_unique_case_insensitively(individual_payment, payment_student):
    PaymentSubmission.objects.create(
        payment=individual_payment,
        utr="UniqueUtr123",
        amount_paid=Decimal("250.00"),
        transaction_date=timezone.localdate(),
        payer_name="Student Name",
        receipt=receipt_file(),
        submitted_by=payment_student,
    )

    other_payment = Payment.objects.create(
        registration=Registration.objects.create(
            event=individual_payment.registration.event,
            student=User.objects.create_user(
                email="second-payment-student@example.com",
                password="test-password-123",
            ),
        ),
        amount_due=Decimal("250.00"),
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentSubmission.objects.create(
            payment=other_payment,
            utr="uniqueutr123",
            amount_paid=Decimal("250.00"),
            transaction_date=timezone.localdate(),
            payer_name="Another Student",
            receipt=receipt_file(),
            submitted_by=payment_student,
        )


@pytest.mark.django_db
def test_payment_allows_only_one_pending_submission(
    individual_payment,
    payment_student,
):
    PaymentSubmission.objects.create(
        payment=individual_payment,
        utr="PENDING001",
        amount_paid=Decimal("250.00"),
        transaction_date=timezone.localdate(),
        payer_name="Student Name",
        receipt=receipt_file(),
        submitted_by=payment_student,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentSubmission.objects.create(
            payment=individual_payment,
            utr="PENDING002",
            amount_paid=Decimal("250.00"),
            transaction_date=timezone.localdate(),
            payer_name="Student Name",
            receipt=receipt_file(),
            submitted_by=payment_student,
        )


@pytest.mark.django_db
def test_rejected_submission_can_be_followed_by_new_attempt(
    individual_payment,
    payment_student,
    payment_event,
):
    first = PaymentSubmission.objects.create(
        payment=individual_payment,
        utr="REJECTED001",
        amount_paid=Decimal("250.00"),
        transaction_date=timezone.localdate(),
        payer_name="Student Name",
        receipt=receipt_file(),
        submitted_by=payment_student,
        status=PaymentSubmission.Status.REJECTED,
    )
    second = PaymentSubmission.objects.create(
        payment=individual_payment,
        utr="RETRY0002",
        amount_paid=Decimal("250.00"),
        transaction_date=timezone.localdate(),
        payer_name="Student Name",
        receipt=receipt_file(),
        submitted_by=payment_student,
    )

    assert first.status == PaymentSubmission.Status.REJECTED
    assert second.status == PaymentSubmission.Status.PENDING
    assert individual_payment.submissions.count() == 2


@pytest.mark.django_db
def test_payment_audit_log_records_actor_and_action(
    individual_payment,
    payment_student,
):
    log = PaymentAuditLog.objects.create(
        payment=individual_payment,
        actor=payment_student,
        action="PAYMENT_CREATED",
        notes="Initial payment obligation created.",
        metadata={"source": "test"},
    )

    assert log.payment == individual_payment
    assert log.actor == payment_student
    assert log.metadata == {"source": "test"}


@pytest.mark.django_db
def test_payment_can_be_owned_by_team(team_payment):
    assert team_payment.team.name == "Payment Test Team"
    assert team_payment.registration_id is None
