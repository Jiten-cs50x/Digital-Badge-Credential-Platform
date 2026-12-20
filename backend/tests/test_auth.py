import pytest
from django.urls import reverse
from rest_framework import status

pytestmark = pytest.mark.django_db


def test_student_can_obtain_jwt_tokens(api_client, student):
    response = api_client.post(
        reverse("token_obtain_pair"),
        {"email": student.email, "password": "TestPass123!"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    assert "access" in response.data
    assert "refresh" in response.data


def test_invalid_password_is_rejected(api_client, student):
    response = api_client.post(
        reverse("token_obtain_pair"),
        {"email": student.email, "password": "WrongPassword"},
        format="json",
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_current_user_requires_authentication(api_client):
    response = api_client.get(reverse("current_user"))
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_current_user_returns_authenticated_user(api_client, student):
    api_client.force_authenticate(user=student)
    response = api_client.get(reverse("current_user"))
    assert response.status_code == status.HTTP_200_OK
    assert response.data["email"] == student.email


def test_refresh_rotates_token_and_blacklists_previous_refresh(api_client, student):
    login = api_client.post(
        reverse("token_obtain_pair"),
        {"email": student.email, "password": "TestPass123!"},
        format="json",
    )
    old_refresh = login.data["refresh"]

    refresh_response = api_client.post(
        reverse("token_refresh"), {"refresh": old_refresh}, format="json"
    )
    assert refresh_response.status_code == status.HTTP_200_OK
    assert "access" in refresh_response.data
    assert "refresh" in refresh_response.data
    assert refresh_response.data["refresh"] != old_refresh

    reused_response = api_client.post(
        reverse("token_refresh"), {"refresh": old_refresh}, format="json"
    )
    assert reused_response.status_code == status.HTTP_401_UNAUTHORIZED

    rotated_response = api_client.post(
        reverse("token_refresh"),
        {"refresh": refresh_response.data["refresh"]},
        format="json",
    )
    assert rotated_response.status_code == status.HTTP_200_OK


def test_logout_blacklists_refresh_token(api_client, student):
    login = api_client.post(
        reverse("token_obtain_pair"),
        {"email": student.email, "password": "TestPass123!"},
        format="json",
    )
    refresh_token = login.data["refresh"]

    logout = api_client.post(
        reverse("token_blacklist"), {"refresh": refresh_token}, format="json"
    )
    assert logout.status_code == status.HTTP_200_OK

    refresh_response = api_client.post(
        reverse("token_refresh"), {"refresh": refresh_token}, format="json"
    )
    assert refresh_response.status_code == status.HTTP_401_UNAUTHORIZED


def test_logout_rejects_malformed_refresh_token(api_client):
    response = api_client.post(
        reverse("token_blacklist"), {"refresh": "not-a-valid-token"}, format="json"
    )
    # SimpleJWT treats an invalid refresh token as an authentication failure.
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
