import pytest
from django.core import mail
from django.core import signing
from django.test import override_settings
from django.urls import reverse
from rest_framework import status

from accounts.models import User
from accounts.verification import VERIFICATION_SALT
from notifications.models import OutboundEmail

pytestmark = pytest.mark.django_db


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_public_registration_creates_unverified_student_and_sends_verification_email(api_client):
    response = api_client.post(
        reverse("student_register"),
        {
            "email": "newstudent@example.com",
            "password": "StrongPassword!928",
            "first_name": "New",
            "last_name": "Student",
            "role": "ADMIN",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    user = User.objects.get(email="newstudent@example.com")
    assert user.role == User.Role.STUDENT
    assert user.is_active is True
    assert user.is_email_verified is False
    queued = OutboundEmail.objects.get(recipient=user.email)
    assert queued.status == OutboundEmail.Status.PENDING
    assert "verify-email?token=" in queued.message


def test_public_registration_rejects_duplicate_email(api_client, student):
    response = api_client.post(
        reverse("student_register"),
        {"email": student.email, "password": "StrongPassword!928"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_public_registration_rejects_weak_password(api_client):
    response = api_client.post(
        reverse("student_register"),
        {"email": "weak@example.com", "password": "123"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "password" in response.data


def test_unverified_student_cannot_obtain_jwt_tokens(api_client):
    user = User.objects.create_user(
        email="pending@example.com",
        password="StrongPassword!928",
        is_active=True,
        is_email_verified=False,
    )
    response = api_client.post(
        reverse("token_obtain_pair"),
        {"email": user.email, "password": "StrongPassword!928"},
        format="json",
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_email_verification_marks_student_verified_and_token_is_one_time(api_client):
    user = User.objects.create_user(
        email="verify@example.com",
        password="StrongPassword!928",
        is_active=True,
        is_email_verified=False,
    )
    token = signing.dumps({"user_id": user.pk}, salt=VERIFICATION_SALT)

    response = api_client.post(
        reverse("verify_email"), {"token": token}, format="json"
    )
    assert response.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.is_active is True
    assert user.is_email_verified is True

    repeated = api_client.post(
        reverse("verify_email"), {"token": token}, format="json"
    )
    assert repeated.status_code == status.HTTP_200_OK
    assert "already verified" in repeated.data["detail"]


def test_email_verification_rejects_invalid_or_expired_token(api_client):
    response = api_client.post(
        reverse("verify_email"), {"token": "invalid-token"}, format="json"
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_resend_verification_email_sends_for_pending_student(api_client):
    User.objects.create_user(
        email="resend@example.com",
        password="StrongPassword!928",
        is_active=True,
        is_email_verified=False,
    )
    response = api_client.post(
        reverse("resend_verification"),
        {"email": "resend@example.com"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assert OutboundEmail.objects.filter(recipient="resend@example.com", status=OutboundEmail.Status.PENDING).count() == 1


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_resend_verification_response_does_not_disclose_unknown_email(api_client):
    response = api_client.post(
        reverse("resend_verification"),
        {"email": "unknown@example.com"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assert OutboundEmail.objects.count() == 0
    assert "If an unverified" in response.data["detail"]
