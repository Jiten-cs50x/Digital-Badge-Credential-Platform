import pytest
from django.urls import reverse
from rest_framework import status

from registrations.models import Registration


pytestmark = pytest.mark.django_db


def test_inactive_admin_cannot_create_events_or_manage_badges(
    api_client, admin
):
    admin.is_active = False
    admin.save(update_fields=["is_active"])
    api_client.force_authenticate(user=admin)

    event_response = api_client.post("/api/v1/events/", {}, format="json")
    badge_response = api_client.get("/api/v1/badge-templates/")

    assert event_response.status_code == status.HTTP_403_FORBIDDEN
    assert badge_response.status_code == status.HTTP_403_FORBIDDEN


def test_inactive_admin_cannot_review_registrations(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student, Registration.Status.PENDING)
    admin.is_active = False
    admin.save(update_fields=["is_active"])
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("registration-review", kwargs={"pk": registration.pk}),
        {"status": Registration.Status.APPROVED},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    registration.refresh_from_db()
    assert registration.status == Registration.Status.PENDING


def test_inactive_accounts_user_cannot_access_payment_review_queue(make_user, api_client):
    accounts_user = make_user("inactive-accounts@example.com", role="ACCOUNTS")
    accounts_user.is_active = False
    accounts_user.save(update_fields=["is_active"])
    api_client.force_authenticate(user=accounts_user)

    response = api_client.get("/api/v1/payments/review-queue/")

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_accounts_user_cannot_access_platform_role_audit(api_client, make_user):
    accounts_user = make_user("accounts-audit@example.com", role="ACCOUNTS")
    api_client.force_authenticate(user=accounts_user)

    response = api_client.get(reverse("role_change_audit"))

    assert response.status_code == status.HTTP_403_FORBIDDEN
