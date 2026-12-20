import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from unittest.mock import patch

from accounts.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def google_claims():
    return {
        "sub": "google-user-123",
        "email": "google.student@example.com",
        "email_verified": True,
        "iss": "https://accounts.google.com",
        "given_name": "Google",
        "family_name": "Student",
    }


def test_google_login_creates_verified_student_and_returns_jwt(monkeypatch, google_claims):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client-id")
    with patch(
        "google.oauth2.id_token.verify_oauth2_token", return_value=google_claims
    ) as verify:
        response = APIClient().post(
            reverse("google_oauth_login"),
            {"credential": "valid-google-id-token"},
            format="json",
        )

    assert response.status_code == status.HTTP_200_OK
    assert {"access", "refresh", "user"}.issubset(response.data)
    user = User.objects.get(email=google_claims["email"])
    assert user.role == User.Role.STUDENT
    assert user.is_email_verified is True
    assert user.has_usable_password() is False
    verify.assert_called_once()


def test_google_login_uses_existing_account_without_changing_role(
    monkeypatch, google_claims
):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client-id")
    existing = User.objects.create_user(
        email=google_claims["email"],
        password="ExistingPass123!",
        role=User.Role.ADMIN,
    )
    with patch(
        "google.oauth2.id_token.verify_oauth2_token", return_value=google_claims
    ):
        response = APIClient().post(
            reverse("google_oauth_login"),
            {"credential": "valid-google-id-token"},
            format="json",
        )

    existing.refresh_from_db()
    assert response.status_code == status.HTTP_200_OK
    assert response.data["user"]["role"] == User.Role.ADMIN
    assert existing.has_usable_password()


def test_google_login_rejects_unverified_google_email(monkeypatch, google_claims):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client-id")
    google_claims["email_verified"] = False
    with patch(
        "google.oauth2.id_token.verify_oauth2_token", return_value=google_claims
    ):
        response = APIClient().post(
            reverse("google_oauth_login"),
            {"credential": "token"},
            format="json",
        )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not User.objects.filter(email=google_claims["email"]).exists()


def test_google_login_rejects_invalid_token(monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client-id")
    with patch(
        "google.oauth2.id_token.verify_oauth2_token", side_effect=ValueError
    ):
        response = APIClient().post(
            reverse("google_oauth_login"),
            {"credential": "invalid"},
            format="json",
        )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_google_login_requires_configuration(monkeypatch):
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    response = APIClient().post(
        reverse("google_oauth_login"),
        {"credential": "token"},
        format="json",
    )
    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


def test_google_login_rejects_inactive_existing_account(monkeypatch, google_claims):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client-id")
    User.objects.create_user(
        email=google_claims["email"],
        password="ExistingPass123!",
        is_active=False,
    )
    with patch(
        "google.oauth2.id_token.verify_oauth2_token", return_value=google_claims
    ):
        response = APIClient().post(
            reverse("google_oauth_login"),
            {"credential": "valid-google-id-token"},
            format="json",
        )
    assert response.status_code == status.HTTP_403_FORBIDDEN
