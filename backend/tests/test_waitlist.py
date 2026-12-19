import pytest
from django.urls import reverse
from rest_framework import status

from registrations.models import Registration

pytestmark = pytest.mark.django_db


def review_url(registration):
    return reverse("registration-review", kwargs={"pk": registration.pk})


def cancel_url(registration):
    return reverse("registration-cancel", kwargs={"pk": registration.pk})


def test_full_event_rejects_additional_student_without_auto_waitlisting(
    api_client, student, another_student, event
):
    event.capacity = 1
    event.save(update_fields=["capacity"])

    api_client.force_authenticate(user=student)
    first = api_client.post(
        reverse("event-register", kwargs={"slug": event.slug}), {}, format="json"
    )
    api_client.force_authenticate(user=another_student)
    second = api_client.post(
        reverse("event-register", kwargs={"slug": event.slug}), {}, format="json"
    )

    assert first.status_code == status.HTTP_201_CREATED
    assert first.data["status"] == Registration.Status.PENDING
    assert second.status_code == status.HTTP_409_CONFLICT
    assert not Registration.objects.filter(
        event=event, student=another_student
    ).exists()


def test_rejection_does_not_auto_promote_waitlisted_student(
    api_client, admin, student, another_student, event, make_registration
):
    pending = make_registration(student, Registration.Status.PENDING)
    waiting = make_registration(another_student, Registration.Status.WAITLISTED)

    api_client.force_authenticate(user=admin)
    response = api_client.post(
        review_url(pending), {"status": "REJECTED"}, format="json"
    )

    assert response.status_code == status.HTTP_200_OK
    waiting.refresh_from_db()
    assert waiting.status == Registration.Status.WAITLISTED


def test_cancellation_does_not_auto_promote_waitlisted_student(
    api_client, student, another_student, event, make_registration
):
    occupying = make_registration(student, Registration.Status.PENDING)
    waiting = make_registration(another_student, Registration.Status.WAITLISTED)

    api_client.force_authenticate(user=student)
    response = api_client.post(cancel_url(occupying), {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    occupying.refresh_from_db()
    waiting.refresh_from_db()
    assert occupying.status == Registration.Status.CANCELLED
    assert waiting.status == Registration.Status.WAITLISTED


def test_student_cannot_cancel_another_students_registration(
    api_client, student, another_student, event, make_registration
):
    other_registration = make_registration(another_student)
    api_client.force_authenticate(user=student)
    response = api_client.post(cancel_url(other_registration), {}, format="json")
    assert response.status_code == status.HTTP_404_NOT_FOUND
