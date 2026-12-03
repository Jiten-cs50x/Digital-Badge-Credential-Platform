import pytest
from django.urls import reverse
from rest_framework import status

from registrations.models import Attendance, Registration

pytestmark = pytest.mark.django_db


def attendance_url(registration):
    return reverse("registration-attendance", kwargs={"pk": registration.pk})


def test_admin_can_mark_attendance_for_approved_registration(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student, Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        attendance_url(registration),
        {"status": "PRESENT", "notes": "Checked in"},
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED
    attendance = Attendance.objects.get(registration=registration)
    assert attendance.status == Attendance.Status.PRESENT
    assert attendance.marked_by == admin


def test_attendance_update_does_not_create_duplicate(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student, Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)
    first = api_client.post(
        attendance_url(registration), {"status": "PRESENT"}, format="json"
    )
    second = api_client.post(
        attendance_url(registration), {"status": "EXCUSED"}, format="json"
    )
    assert first.status_code == status.HTTP_201_CREATED
    assert second.status_code == status.HTTP_200_OK
    assert Attendance.objects.filter(registration=registration).count() == 1
    assert Attendance.objects.get(registration=registration).status == "EXCUSED"


def test_student_cannot_mark_attendance(
    api_client, student, another_student, event, make_registration
):
    registration = make_registration(another_student, Registration.Status.APPROVED)
    api_client.force_authenticate(user=student)
    response = api_client.post(
        attendance_url(registration), {"status": "PRESENT"}, format="json"
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_attendance_rejected_for_unapproved_registration(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student, Registration.Status.PENDING)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        attendance_url(registration), {"status": "PRESENT"}, format="json"
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not Attendance.objects.filter(registration=registration).exists()
