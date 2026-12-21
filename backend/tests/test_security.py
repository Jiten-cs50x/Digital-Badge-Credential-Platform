import pytest
from django.urls import reverse
from rest_framework import status

from registrations.models import Registration

pytestmark = pytest.mark.django_db


def test_student_cannot_view_another_students_registration_detail(
    api_client, student, another_student, event, make_registration
):
    other_registration = make_registration(another_student)
    api_client.force_authenticate(user=student)
    response = api_client.get(
        reverse("registration-detail", kwargs={"pk": other_registration.pk})
    )
    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_admin_can_view_all_registrations(
    api_client, admin, student, another_student, event, make_registration
):
    make_registration(student)
    make_registration(another_student)
    api_client.force_authenticate(user=admin)
    response = api_client.get(reverse("registration-list"))
    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 2


def test_invalid_attendance_status_is_rejected(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student, Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        reverse("registration-attendance", kwargs={"pk": registration.pk}),
        {"status": "MAYBE"},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
