import pytest
from django.urls import reverse
from rest_framework import status

from registrations.models import Registration

pytestmark = pytest.mark.django_db


def review_url(registration):
    return reverse("registration-review", kwargs={"pk": registration.pk})


def test_admin_can_approve_pending_registration(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        review_url(registration),
        {"status": "APPROVED", "review_notes": "Verified"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    registration.refresh_from_db()
    assert registration.status == Registration.Status.APPROVED
    assert registration.reviewed_by == admin
    assert registration.reviewed_at is not None
    assert registration.review_notes == "Verified"


def test_student_cannot_review_registration(
    api_client, student, another_student, event, make_registration
):
    registration = make_registration(another_student)
    api_client.force_authenticate(user=student)
    response = api_client.post(
        review_url(registration), {"status": "APPROVED"}, format="json"
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_non_pending_registration_cannot_be_reviewed(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student, Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        review_url(registration), {"status": "REJECTED"}, format="json"
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_invalid_review_status_is_rejected(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        review_url(registration), {"status": "WAITLISTED"}, format="json"
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
