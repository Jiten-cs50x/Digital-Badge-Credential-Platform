from urllib.parse import parse_qs, urlparse

import pytest
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status

from accounts.models import User
from notifications.models import OutboundEmail

pytestmark = pytest.mark.django_db


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_password_reset_request_sends_email_with_uid_and_token(api_client):
    user = User.objects.create_user(
        email="reset@example.com",
        password="OriginalPassword!928",
        is_active=True,
        is_email_verified=True,
    )

    response = api_client.post(
        reverse("password_reset_request"),
        {"email": user.email},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    queued = OutboundEmail.objects.get(recipient=user.email)
    assert queued.status == OutboundEmail.Status.PENDING
    reset_url = next(
        line for line in queued.message.splitlines()
        if "/reset-password?" in line
    )
    query = parse_qs(urlparse(reset_url).query)
    assert query["uid"]
    assert query["token"]


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_password_reset_request_does_not_disclose_unknown_or_unverified_email(api_client):
    User.objects.create_user(
        email="pending-reset@example.com",
        password="OriginalPassword!928",
        is_active=True,
        is_email_verified=False,
    )

    unknown = api_client.post(
        reverse("password_reset_request"),
        {"email": "unknown@example.com"},
        format="json",
    )
    pending = api_client.post(
        reverse("password_reset_request"),
        {"email": "pending-reset@example.com"},
        format="json",
    )

    assert unknown.status_code == pending.status_code == status.HTTP_200_OK
    assert unknown.data == pending.data
    assert OutboundEmail.objects.count() == 0


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_password_reset_changes_password_and_invalidates_refresh_tokens(api_client):
    user = User.objects.create_user(
        email="change-password@example.com",
        password="OriginalPassword!928",
        is_active=True,
        is_email_verified=True,
    )
    login = api_client.post(
        reverse("token_obtain_pair"),
        {"email": user.email, "password": "OriginalPassword!928"},
        format="json",
    )
    assert login.status_code == status.HTTP_200_OK
    old_refresh = login.data["refresh"]

    api_client.post(
        reverse("password_reset_request"),
        {"email": user.email},
        format="json",
    )
    queued = OutboundEmail.objects.get(recipient=user.email)
    reset_url = next(
        line for line in queued.message.splitlines()
        if "/reset-password?" in line
    )
    query = parse_qs(urlparse(reset_url).query)

    response = api_client.post(
        reverse("password_reset_confirm"),
        {
            "uid": query["uid"][0],
            "token": query["token"][0],
            "new_password": "BrandNewPassword!483",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.check_password("BrandNewPassword!483")

    old_refresh_response = api_client.post(
        reverse("token_refresh"), {"refresh": old_refresh}, format="json"
    )
    assert old_refresh_response.status_code == status.HTTP_401_UNAUTHORIZED

    new_login = api_client.post(
        reverse("token_obtain_pair"),
        {"email": user.email, "password": "BrandNewPassword!483"},
        format="json",
    )
    assert new_login.status_code == status.HTTP_200_OK


def test_password_reset_rejects_invalid_token_and_weak_password(api_client):
    user = User.objects.create_user(
        email="invalid-reset@example.com",
        password="OriginalPassword!928",
        is_active=True,
        is_email_verified=True,
    )
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    uid = urlsafe_base64_encode(force_bytes(user.pk))
    invalid = api_client.post(
        reverse("password_reset_confirm"),
        {
            "uid": uid,
            "token": "invalid-token",
            "new_password": "BrandNewPassword!483",
        },
        format="json",
    )
    weak = api_client.post(
        reverse("password_reset_confirm"),
        {
            "uid": uid,
            "token": "invalid-token",
            "new_password": "123",
        },
        format="json",
    )

    assert invalid.status_code == status.HTTP_400_BAD_REQUEST
    assert weak.status_code == status.HTTP_400_BAD_REQUEST


def test_password_reset_token_cannot_be_reused(api_client):
    user = User.objects.create_user(
        email="reuse-reset@example.com",
        password="OriginalPassword!928",
        is_active=True,
        is_email_verified=True,
    )
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    payload = {
        "uid": uid,
        "token": token,
        "new_password": "BrandNewPassword!483",
    }

    first = api_client.post(reverse("password_reset_confirm"), payload, format="json")
    second = api_client.post(reverse("password_reset_confirm"), payload, format="json")

    assert first.status_code == status.HTTP_200_OK
    assert second.status_code == status.HTTP_400_BAD_REQUEST
