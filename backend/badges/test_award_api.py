import pytest
from django.urls import reverse
from rest_framework import status

from badges.models import BadgeAward, BadgeTemplate, EventBadge
from registrations.models import Attendance, Registration

pytestmark = pytest.mark.django_db


def make_event_badge(event, admin, name="Participation", rules=None, active=True):
    template = BadgeTemplate.objects.create(name=name, created_by=admin)
    return EventBadge.objects.create(
        event=event,
        badge_template=template,
        eligibility_rules=rules or {},
        is_active=active,
    )


def award_url(event, event_badge):
    return reverse(
        "event-badge-awards",
        kwargs={"event_slug": event.slug, "event_badge_id": event_badge.pk},
    )


def generation_url(event, event_badge):
    return reverse(
        "event-badge-generate-attendance-awards",
        kwargs={"event_slug": event.slug, "event_badge_id": event_badge.pk},
    )


def test_admin_can_manually_nominate_approved_student(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        award_url(event, event_badge),
        {"student_id": student.pk, "eligibility_reason": "Selected by the event panel."},
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["source"] == BadgeAward.Source.MANUAL
    assert response.data["status"] == BadgeAward.Status.PENDING
    assert BadgeAward.objects.get().student == student


def test_manual_nomination_requires_approved_registration(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.PENDING)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        award_url(event, event_badge),
        {"student_id": student.pk},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 0


def test_manual_nomination_rejects_duplicate_award(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.APPROVED)
    BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        award_url(event, event_badge),
        {"student_id": student.pk},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 1


def test_student_cannot_create_or_list_awards(
    api_client, student, admin, event, another_student, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(another_student, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=student)

    create_response = api_client.post(
        award_url(event, event_badge),
        {"student_id": another_student.pk},
        format="json",
    )
    list_response = api_client.get(award_url(event, event_badge))

    assert create_response.status_code == status.HTTP_403_FORBIDDEN
    assert list_response.status_code == status.HTTP_403_FORBIDDEN
    assert BadgeAward.objects.count() == 0


def test_attendance_generation_creates_pending_awards_only_for_present_students(
    api_client, admin, event, make_registration, make_user
):
    event_badge = make_event_badge(event, admin, rules={"attendance": "PRESENT"})
    present = make_user("present-award@example.com")
    absent = make_user("absent-award@example.com")
    pending = make_user("pending-award@example.com")

    present_registration = make_registration(present, status=Registration.Status.APPROVED)
    absent_registration = make_registration(absent, status=Registration.Status.APPROVED)
    make_registration(pending, status=Registration.Status.PENDING)

    Attendance.objects.create(
        registration=present_registration,
        status=Attendance.Status.PRESENT,
        marked_by=admin,
    )
    Attendance.objects.create(
        registration=absent_registration,
        status=Attendance.Status.ABSENT,
        marked_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["created_count"] == 1
    award = BadgeAward.objects.get()
    assert award.student == present
    assert award.status == BadgeAward.Status.PENDING
    assert award.source == BadgeAward.Source.ATTENDANCE
    assert not BadgeAward.objects.filter(student__in=[absent, pending]).exists()


def test_attendance_generation_is_idempotent(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    registration = make_registration(student, status=Registration.Status.APPROVED)
    Attendance.objects.create(
        registration=registration,
        status=Attendance.Status.PRESENT,
        marked_by=admin,
    )
    api_client.force_authenticate(user=admin)
    url = generation_url(event, event_badge)

    first_response = api_client.post(url, {}, format="json")
    second_response = api_client.post(url, {}, format="json")

    assert first_response.data["created_count"] == 1
    assert second_response.data["created_count"] == 0
    assert second_response.data["already_awarded_count"] == 1
    assert BadgeAward.objects.count() == 1


def test_attendance_generation_uses_configured_attendance_status(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin, rules={"attendance": "EXCUSED"})
    registration = make_registration(student, status=Registration.Status.APPROVED)
    Attendance.objects.create(
        registration=registration,
        status=Attendance.Status.EXCUSED,
        marked_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["created_count"] == 1
    assert BadgeAward.objects.get().student == student


def test_attendance_generation_rejects_invalid_criterion(
    api_client, admin, event
):
    event_badge = make_event_badge(event, admin, rules={"attendance": "LATE"})
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 0


def test_attendance_generation_rejects_inactive_event_badge(
    api_client, admin, event
):
    event_badge = make_event_badge(event, admin, active=False)
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 0


def test_student_cannot_generate_attendance_awards(api_client, student, admin, event):
    event_badge = make_event_badge(event, admin)
    api_client.force_authenticate(user=student)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert BadgeAward.objects.count() == 0
