import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.throttling import ScopedRateThrottle

pytestmark = pytest.mark.django_db


def test_student_registration_is_rate_limited(api_client, monkeypatch):
    cache.clear()
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", {"student_registration": "2/hour"}
    )
    first = api_client.post(reverse("student_register"), {}, format="json")
    second = api_client.post(reverse("student_register"), {}, format="json")
    third = api_client.post(reverse("student_register"), {}, format="json")

    assert first.status_code == status.HTTP_400_BAD_REQUEST
    assert second.status_code == status.HTTP_400_BAD_REQUEST
    assert third.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert "Retry-After" in third


def test_login_is_rate_limited(api_client, student, monkeypatch):
    cache.clear()
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"auth_login": "1/minute"})
    first = api_client.post(
        reverse("token_obtain_pair"),
        {"email": student.email, "password": "WrongPassword"},
        format="json",
    )
    second = api_client.post(
        reverse("token_obtain_pair"),
        {"email": student.email, "password": "WrongPassword"},
        format="json",
    )

    assert first.status_code == status.HTTP_401_UNAUTHORIZED
    assert second.status_code == status.HTTP_429_TOO_MANY_REQUESTS
