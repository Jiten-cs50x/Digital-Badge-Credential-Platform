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
