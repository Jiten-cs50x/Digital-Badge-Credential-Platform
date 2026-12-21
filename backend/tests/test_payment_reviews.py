from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from PIL import Image

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from events.models import Event
from payments.models import EventPaymentConfig, Payment, PaymentAuditLog, PaymentSubmission
from notifications.models import OutboundEmail
from registrations.models import Registration, Team, TeamMembership

User = get_user_model()


def valid_png_upload(name):
    buffer = BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")




@pytest.fixture
def payment_review_setup(db):
    admin = User.objects.create_user(
        email="review-admin@example.com",
        password="test-password-123",
        role=User.Role.ADMIN,
    )
    accounts = User.objects.create_user(
        email="accounts-reviewer@example.com",
        password="test-password-123",
        role=User.Role.ACCOUNTS,
    )
    student = User.objects.create_user(
        email="review-student@example.com",
        password="test-password-123",
    )
    now = timezone.now()
    event = Event.objects.create(
        title="Payment Review Event",
        description="Payment review tests",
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
    EventPaymentConfig.objects.create(
        event=event,
        is_paid=True,
        fee_amount=Decimal("250.00"),
        upi_id="college@upi",
    )
    registration = Registration.objects.create(event=event, student=student)
    payment = Payment.objects.create(
        registration=registration,
        amount_due=Decimal("250.00"),
        upi_id_snapshot="college@upi",
    )
    submission = PaymentSubmission.objects.create(
        payment=payment,
        utr="REVIEWUTR123",
        amount_paid=Decimal("250.00"),
        transaction_date=timezone.localdate(),
        payer_name="Student Payer",
        receipt=valid_png_upload("review-receipt.png"),
        submitted_by=student,
    )
    accounts_client = APIClient()
    accounts_client.force_authenticate(accounts)
    student_client = APIClient()
    student_client.force_authenticate(student)
    admin_client = APIClient()
    admin_client.force_authenticate(admin)
    return {
        "admin": admin,
        "accounts": accounts,
        "student": student,
        "event": event,
        "registration": registration,
        "payment": payment,
        "submission": submission,
        "accounts_client": accounts_client,
        "student_client": student_client,
        "admin_client": admin_client,
    }


@pytest.mark.django_db
def test_accounts_can_view_pending_payment_review_queue(payment_review_setup):
    setup = payment_review_setup
    response = setup["accounts_client"].get("/api/v1/payments/review-queue/")

    assert response.status_code == 200
    assert response.data["count"] == 1
    assert len(response.data["results"]) == 1
    result = response.data["results"][0]
    assert result["id"] == str(setup["submission"].pk)
    assert result["event_title"] == setup["event"].title
    assert result["owner_type"] == "REGISTRATION"
    assert result["amount_due"] == "250.00"
    assert "receipt" not in result


@pytest.mark.django_db
def test_non_accounts_users_cannot_access_payment_review_queue(payment_review_setup):
    setup = payment_review_setup
    response = setup["student_client"].get("/api/v1/payments/review-queue/")
    assert response.status_code == 403


@pytest.mark.django_db
def test_accounts_can_verify_submission_and_payment(payment_review_setup):
    setup = payment_review_setup
    response = setup["accounts_client"].post(
        f"/api/v1/payments/submissions/{setup['submission'].pk}/review/",
        {"status": "VERIFIED", "review_notes": "Matched against college bank statement."},
        format="json",
    )

    assert response.status_code == 200
    setup["submission"].refresh_from_db()
    setup["payment"].refresh_from_db()
    assert setup["submission"].status == PaymentSubmission.Status.VERIFIED
    assert setup["submission"].reviewed_by == setup["accounts"]
    assert setup["submission"].reviewed_at is not None
    assert setup["payment"].status == Payment.Status.VERIFIED
    assert PaymentAuditLog.objects.filter(
        payment=setup["payment"],
        submission=setup["submission"],
        actor=setup["accounts"],
        action="PAYMENT_VERIFIED",
    ).exists()
    notification = OutboundEmail.objects.get(recipient=setup["student"].email)
    assert notification.status == OutboundEmail.Status.PENDING
    assert "verified" in notification.message.lower()


@pytest.mark.django_db
def test_accounts_rejection_requires_reason(payment_review_setup):
    setup = payment_review_setup
    response = setup["accounts_client"].post(
        f"/api/v1/payments/submissions/{setup['submission'].pk}/review/",
        {"status": "REJECTED", "review_notes": "   "},
        format="json",
    )

    assert response.status_code == 400
    setup["submission"].refresh_from_db()
    assert setup["submission"].status == PaymentSubmission.Status.PENDING
    assert setup["payment"].status == Payment.Status.PENDING


@pytest.mark.django_db
def test_accounts_can_reject_submission_and_student_can_resubmit(payment_review_setup):
    setup = payment_review_setup
    response = setup["accounts_client"].post(
        f"/api/v1/payments/submissions/{setup['submission'].pk}/review/",
        {"status": "REJECTED", "review_notes": "UTR does not appear in the college account."},
        format="json",
    )

    assert response.status_code == 200
    setup["submission"].refresh_from_db()
    setup["payment"].refresh_from_db()
    assert setup["submission"].status == PaymentSubmission.Status.REJECTED
    assert setup["payment"].status == Payment.Status.REJECTED

    retry = setup["student_client"].post(
        f"/api/v1/payments/{setup['payment'].pk}/submissions/",
        {
            "utr": "RETRYUTR456",
            "amount_paid": "250.00",
            "transaction_date": timezone.localdate().isoformat(),
            "payer_name": "Student Payer",
            "receipt": valid_png_upload("retry.png"),
        },
        format="multipart",
    )

    assert retry.status_code == 201
    setup["payment"].refresh_from_db()
    assert setup["payment"].status == Payment.Status.PENDING
    assert setup["payment"].submissions.count() == 2


@pytest.mark.django_db
def test_only_accounts_can_download_private_payment_receipt(payment_review_setup):
    setup = payment_review_setup
    url = f"/api/v1/payments/submissions/{setup['submission'].pk}/receipt/"

    accounts_response = setup["accounts_client"].get(url)
    assert accounts_response.status_code == 200
    assert accounts_response["Content-Disposition"].startswith("attachment;")
    assert accounts_response["Cache-Control"] == "private, no-store"

    student_response = setup["student_client"].get(url)
    assert student_response.status_code == 403

    admin_response = setup["admin_client"].get(url)
    assert admin_response.status_code == 403


@pytest.mark.django_db
def test_accounts_cannot_approve_registration(payment_review_setup):
    setup = payment_review_setup
    response = setup["accounts_client"].post(
        f"/api/v1/registrations/{setup['registration'].pk}/review/",
        {"status": "APPROVED"},
        format="json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_admin_cannot_approve_paid_registration_before_payment_verification(payment_review_setup):
    setup = payment_review_setup
    response = setup["admin_client"].post(
        f"/api/v1/registrations/{setup['registration'].pk}/review/",
        {"status": "APPROVED"},
        format="json",
    )
    assert response.status_code == 409
    setup["registration"].refresh_from_db()
    assert setup["registration"].status == Registration.Status.PENDING


@pytest.mark.django_db
def test_admin_can_approve_paid_registration_after_payment_verification(payment_review_setup):
    setup = payment_review_setup
    setup["payment"].status = Payment.Status.VERIFIED
    setup["payment"].save(update_fields=["status"])

    response = setup["admin_client"].post(
        f"/api/v1/registrations/{setup['registration'].pk}/review/",
        {"status": "APPROVED"},
        format="json",
    )

    assert response.status_code == 200
    setup["registration"].refresh_from_db()
    assert setup["registration"].status == Registration.Status.APPROVED


@pytest.mark.django_db
def test_paid_team_cannot_be_approved_before_team_payment_verification(payment_review_setup):
    setup = payment_review_setup
    team_student = User.objects.create_user(
        email="team-review-student@example.com",
        password="test-password-123",
    )
    team = Team.objects.create(
        event=setup["event"],
        name="Payment Review Team",
        leader=team_student,
        status=Team.Status.PENDING,
    )
    TeamMembership.objects.create(
        team=team,
        student=team_student,
        role=TeamMembership.Role.LEADER,
        status=TeamMembership.Status.ACCEPTED,
        invited_by=team_student,
    )
    team_payment = Payment.objects.create(team=team, amount_due=Decimal("250.00"))

    response = setup["admin_client"].post(
        f"/api/v1/teams/{team.pk}/review/",
        {"status": "APPROVED"},
        format="json",
    )

    assert response.status_code == 409
    team.refresh_from_db()
    assert team.status == Team.Status.PENDING
    assert not Registration.objects.filter(event=setup["event"], student=setup["student"], status=Registration.Status.APPROVED).exists()

    team_payment.status = Payment.Status.VERIFIED
    team_payment.save(update_fields=["status"])
    response = setup["admin_client"].post(
        f"/api/v1/teams/{team.pk}/review/",
        {"status": "APPROVED"},
        format="json",
    )
    assert response.status_code == 200
    team.refresh_from_db()
    assert team.status == Team.Status.APPROVED
