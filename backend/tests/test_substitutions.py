import pytest
from django.urls import reverse
from rest_framework import status

from registrations.models import ParticipantSubstitution, Registration

pytestmark = pytest.mark.django_db


def substitute_url(registration):
    return reverse("registration-substitute", kwargs={"pk": registration.pk})


def test_admin_can_substitute_pending_individual_registration(
    api_client, admin, student, another_student, event, make_registration
):
    original = make_registration(student, Registration.Status.PENDING)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "Original participant unavailable."},
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    original.refresh_from_db()
    replacement = Registration.objects.get(event=event, student=another_student)
    assert original.status == Registration.Status.REPLACED
    assert replacement.status == Registration.Status.PENDING
    assert replacement.answers == original.answers
    assert ParticipantSubstitution.objects.filter(
        original_registration=original,
        replacement_registration=replacement,
        changed_by=admin,
    ).exists()


def test_admin_substitution_preserves_approved_status_without_extra_capacity(
    api_client, admin, student, another_student, event, make_registration
):
    event.capacity = 1
    event.save(update_fields=["capacity"])
    original = make_registration(student, Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "Approved replacement."},
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    original.refresh_from_db()
    replacement = Registration.objects.get(event=event, student=another_student)
    assert original.status == Registration.Status.REPLACED
    assert replacement.status == Registration.Status.APPROVED
    assert Registration.objects.filter(
        event=event, status=Registration.Status.APPROVED
    ).count() == 1


def test_substitution_is_allowed_after_registration_closes(
    api_client, admin, student, another_student, event, make_registration
):
    from django.utils import timezone

    event.registration_closes_at = timezone.now()
    event.save(update_fields=["registration_closes_at"])
    original = make_registration(student, Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "Event-day replacement."},
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED


def test_non_admin_cannot_substitute(
    api_client, student, another_student, make_registration
):
    original = make_registration(student)
    api_client.force_authenticate(user=student)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "Trying substitution."},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_substitute_must_be_an_active_student_account(
    api_client, admin, student, make_user, event, make_registration
):
    original = make_registration(student)
    inactive = make_user("inactive@example.com")
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": inactive.pk, "reason": "Replacement."},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert original.status == Registration.Status.PENDING


def test_substitute_cannot_already_be_registered_for_event(
    api_client, admin, student, another_student, event, make_registration
):
    original = make_registration(student)
    make_registration(another_student, Registration.Status.CANCELLED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "Replacement."},
        format="json",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    original.refresh_from_db()
    assert original.status == Registration.Status.PENDING


def test_rejected_or_cancelled_registration_cannot_be_substituted(
    api_client, admin, student, another_student, make_registration
):
    original = make_registration(student, Registration.Status.REJECTED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "Replacement."},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not Registration.objects.filter(student=another_student).exists()


def test_substitution_requires_a_reason(
    api_client, admin, student, another_student, make_registration
):
    original = make_registration(student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "   "},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert original.status == Registration.Status.PENDING


def test_substitution_replacement_gets_own_attendance_record(
    api_client, admin, student, another_student, event, make_registration
):
    from registrations.models import Attendance

    original = make_registration(student, Registration.Status.APPROVED)
    Attendance.objects.create(
        registration=original,
        status=Attendance.Status.ABSENT,
        marked_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        substitute_url(original),
        {"student_id": another_student.pk, "reason": "Participant unavailable."},
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    replacement = Registration.objects.get(event=event, student=another_student)
    assert not Attendance.objects.filter(registration=replacement).exists()
