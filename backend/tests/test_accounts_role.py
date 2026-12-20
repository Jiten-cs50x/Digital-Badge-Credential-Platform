import pytest
from django.urls import reverse
from rest_framework import status

from accounts.models import User
from registrations.models import Registration


pytestmark = pytest.mark.django_db


def test_accounts_user_can_authenticate_and_role_is_returned(api_client, make_user):
    accounts_user = make_user("accounts@example.com", role=User.Role.ACCOUNTS)

    login_response = api_client.post(
        reverse("token_obtain_pair"),
        {"email": accounts_user.email, "password": "TestPass123!"},
        format="json",
    )

    assert login_response.status_code == status.HTTP_200_OK
    assert "access" in login_response.data
    assert "refresh" in login_response.data

    api_client.force_authenticate(user=accounts_user)
    current_user_response = api_client.get(reverse("current_user"))

    assert current_user_response.status_code == status.HTTP_200_OK
    assert current_user_response.data["role"] == User.Role.ACCOUNTS


def test_accounts_user_cannot_create_or_modify_events(api_client, make_user, event):
    accounts_user = make_user("accounts-events@example.com", role=User.Role.ACCOUNTS)
    api_client.force_authenticate(user=accounts_user)

    create_response = api_client.post(reverse("event-list"), {}, format="json")
    update_response = api_client.patch(
        reverse("event-detail", kwargs={"slug": event.slug}),
        {"title": "Unauthorized update"},
        format="json",
    )

    assert create_response.status_code == status.HTTP_403_FORBIDDEN
    assert update_response.status_code == status.HTTP_403_FORBIDDEN


def test_accounts_user_cannot_approve_registrations(
    api_client, make_user, student, make_registration
):
    accounts_user = make_user("accounts-review@example.com", role=User.Role.ACCOUNTS)
    registration = make_registration(student)
    api_client.force_authenticate(user=accounts_user)

    response = api_client.post(
        reverse("registration-review", kwargs={"pk": registration.pk}),
        {"status": Registration.Status.APPROVED},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    registration.refresh_from_db()
    assert registration.status == Registration.Status.PENDING


def test_accounts_user_cannot_manage_badge_templates(api_client, make_user):
    accounts_user = make_user("accounts-badges@example.com", role=User.Role.ACCOUNTS)
    api_client.force_authenticate(user=accounts_user)

    response = api_client.post(
        reverse("badge-template-list"),
        {"name": "Restricted", "description": "Should not be created."},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
