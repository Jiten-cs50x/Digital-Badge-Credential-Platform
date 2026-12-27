from datetime import timedelta
from io import BytesIO
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from events.models import Event
from payments.models import EventPaymentConfig, Payment, PaymentSubmission
from payments.storage import private_payment_storage
from registrations.models import Registration, Team, TeamMembership

User = get_user_model()


@pytest.fixture
def submission_setup(db):
    admin = User.objects.create_user(
        email="evidence-admin@example.com", password="test-password-123",
        role=User.Role.ADMIN,
    )
    student = User.objects.create_user(
        email="evidence-student@example.com", password="test-password-123",
    )
    other = User.objects.create_user(
        email="evidence-other@example.com", password="test-password-123",
    )
    now = timezone.now()
    event = Event.objects.create(
        title="Evidence Event", description="Payment evidence tests", venue="Campus",
        starts_at=now + timedelta(days=10), ends_at=now + timedelta(days=10, hours=2),
        registration_opens_at=now + timedelta(days=1),
        registration_closes_at=now + timedelta(days=8), created_by=admin,
        team_registration_enabled=True, min_team_size=1, max_team_size=5,
    )
    EventPaymentConfig.objects.create(
        event=event, is_paid=True, fee_amount=Decimal("250.00"),
        upi_id="college@upi", instructions="Pay college account.",
    )
    registration = Registration.objects.create(event=event, student=student)
    payment = Payment.objects.create(
        registration=registration, amount_due=Decimal("250.00"),
        upi_id_snapshot="college@upi", instructions_snapshot="Pay college account.",
    )
    client = APIClient()
    client.force_authenticate(student)
    return {
        "client": client, "student": student, "other": other,
        "event": event, "registration": registration, "payment": payment,
    }


def valid_receipt():
    buffer = BytesIO()
    Image.new("RGB", (8, 8), color="white").save(buffer, format="PNG")
    return SimpleUploadedFile(
        "receipt.png",
        buffer.getvalue(),
        content_type="image/png",
    )


def evidence_payload(**overrides):
    payload = {
        "utr": "ABC123456789",
        "amount_paid": "250.00",
        "transaction_date": timezone.localdate().isoformat(),
        "payer_name": "Student Payer",
        "receipt": valid_receipt(),
    }
    payload.update(overrides)
    return payload


@pytest.mark.django_db
def test_student_can_submit_payment_evidence(submission_setup):
    client = submission_setup["client"]
    payment = submission_setup["payment"]

    response = client.post(
        f"/api/v1/payments/{payment.pk}/submissions/",
        evidence_payload(),
        format="multipart",
    )

    assert response.status_code == 201
    submission = PaymentSubmission.objects.get(pk=response.data["id"])
    payment.refresh_from_db()
    assert submission.status == PaymentSubmission.Status.PENDING
    assert submission.submitted_by == submission_setup["student"]
    assert payment.status == Payment.Status.PENDING
    assert submission.audit_logs.filter(action="PAYMENT_EVIDENCE_SUBMITTED").exists()


@pytest.mark.django_db
def test_student_cannot_submit_for_another_student(submission_setup):
    payment = submission_setup["payment"]
    client = APIClient()
    client.force_authenticate(submission_setup["other"])

    response = client.post(
        f"/api/v1/payments/{payment.pk}/submissions/",
        evidence_payload(),
        format="multipart",
    )

    assert response.status_code == 403
    assert not payment.submissions.exists()


@pytest.mark.django_db
def test_submission_requires_exact_amount(submission_setup):
    payment = submission_setup["payment"]
    response = submission_setup["client"].post(
        f"/api/v1/payments/{payment.pk}/submissions/",
        evidence_payload(amount_paid="249.00"),
        format="multipart",
    )
    assert response.status_code == 400
    assert not payment.submissions.exists()


@pytest.mark.django_db
@pytest.mark.parametrize("name,content_type,body", [
    ("receipt.exe", "application/octet-stream", b"not-a-receipt"),
    ("receipt.png", "image/png", b"not-a-png"),
    ("receipt.pdf", "application/pdf", b"not-a-pdf"),
])
def test_submission_rejects_invalid_receipt(name, content_type, body, submission_setup):
    receipt = SimpleUploadedFile(name, body, content_type=content_type)
    payment = submission_setup["payment"]
    response = submission_setup["client"].post(
        f"/api/v1/payments/{payment.pk}/submissions/",
        evidence_payload(receipt=receipt),
        format="multipart",
    )
    assert response.status_code == 400
    assert not payment.submissions.exists()


@pytest.mark.django_db
def test_submission_rejects_future_transaction_date(submission_setup):
    future = (timezone.localdate() + timedelta(days=1)).isoformat()
    response = submission_setup["client"].post(
        f"/api/v1/payments/{submission_setup['payment'].pk}/submissions/",
        evidence_payload(transaction_date=future),
        format="multipart",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_second_pending_submission_is_rejected(submission_setup):
    payment = submission_setup["payment"]
    first = submission_setup["client"].post(
        f"/api/v1/payments/{payment.pk}/submissions/",
        evidence_payload(), format="multipart",
    )
    assert first.status_code == 201
    second = submission_setup["client"].post(
        f"/api/v1/payments/{payment.pk}/submissions/",
        evidence_payload(utr="SECOND123456"), format="multipart",
    )
    assert second.status_code == 400
    assert payment.submissions.count() == 1


@pytest.mark.django_db
def test_student_payment_list_does_not_expose_receipt_url(submission_setup):
    payment = submission_setup["payment"]
    submission_setup["client"].post(
        f"/api/v1/payments/{payment.pk}/submissions/", evidence_payload(), format="multipart",
    )
    response = submission_setup["client"].get("/api/v1/payments/mine/")
    assert response.status_code == 200
    assert response.data["count"] == 1
    result = response.data["results"][0]
    assert str(payment.pk) == result["id"]
    assert result["submissions"]
    assert "receipt" not in result["submissions"][0]


@pytest.mark.django_db
def test_payment_receipt_is_stored_outside_public_media(submission_setup):
    payment = submission_setup["payment"]
    response = submission_setup["client"].post(
        f"/api/v1/payments/{payment.pk}/submissions/",
        evidence_payload(), format="multipart",
    )
    assert response.status_code == 201
    submission = PaymentSubmission.objects.get(pk=response.data["id"])

    # Assert the configured private storage backend is used without assuming
    # that the backend exposes a local filesystem path (R2 does not).
    assert submission.receipt.storage is private_payment_storage
    assert private_payment_storage.exists(submission.receipt.name)
    with pytest.raises(ValueError):
        _ = submission.receipt.url
