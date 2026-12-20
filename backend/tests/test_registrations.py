import pytest
from django.urls import reverse
from rest_framework import status

from registrations.models import Registration

pytestmark = pytest.mark.django_db


def register_url(event):
    return reverse("event-register", kwargs={"slug": event.slug})


def test_student_can_register(api_client, student, event):
    api_client.force_authenticate(user=student)
    response = api_client.post(
        register_url(event),
        {"answers": {"department": "CSE"}},
        format="json",
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["status"] == Registration.Status.PENDING
    assert Registration.objects.filter(event=event, student=student).exists()


def test_duplicate_registration_is_rejected(api_client, student, event):
    api_client.force_authenticate(user=student)
    first = api_client.post(register_url(event), {}, format="json")
    second = api_client.post(register_url(event), {}, format="json")
    assert first.status_code == status.HTTP_201_CREATED
    assert second.status_code == status.HTTP_400_BAD_REQUEST
    assert second.data["detail"] == "You have already registered for this event."


def test_admin_cannot_register(api_client, admin, event):
    api_client.force_authenticate(user=admin)
    response = api_client.post(register_url(event), {}, format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_registration_requires_authentication(api_client, event):
    response = api_client.post(register_url(event), {}, format="json")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_student_only_sees_own_registrations(
    api_client, student, another_student, event, make_registration
):
    own = make_registration(student)
    make_registration(another_student)
    api_client.force_authenticate(user=student)
    response = api_client.get(reverse("registration-list"))
    assert response.status_code == status.HTTP_200_OK
    ids = {item["id"] for item in response.data["results"]}
    assert str(own.pk) in ids
    assert len(ids) == 1


def test_me_endpoint_returns_only_current_student(
    api_client, student, another_student, event, make_registration
):
    own = make_registration(student)
    make_registration(another_student)
    api_client.force_authenticate(user=student)
    response = api_client.get(reverse("registration-me"))
    assert response.status_code == status.HTTP_200_OK
    assert [item["id"] for item in response.data["results"]] == [str(own.pk)]
