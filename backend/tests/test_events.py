import pytest
from django.urls import reverse
from rest_framework import status

from events.models import Event

pytestmark = pytest.mark.django_db


def test_public_user_sees_published_events(api_client, event):
    response = api_client.get(reverse("event-list"))
    assert response.status_code == status.HTTP_200_OK
    assert any(
        item["slug"] == event.slug for item in response.data["results"]
    )


def test_student_cannot_create_event(api_client, student):
    api_client.force_authenticate(user=student)
    response = api_client.post(
        reverse("event-list"),
        {},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_admin_can_create_event(api_client, admin):
    api_client.force_authenticate(user=admin)
    from django.utils import timezone
    from datetime import timedelta

    now = timezone.now()
    payload = {
        "title": "Created Through API",
        "description": "Test description",
        "venue": "Test Hall",
        "starts_at": (now + timedelta(days=10)).isoformat(),
        "ends_at": (now + timedelta(days=10, hours=2)).isoformat(),
        "registration_opens_at": (now - timedelta(hours=1)).isoformat(),
        "registration_closes_at": (now + timedelta(days=8)).isoformat(),
        "capacity": 30,
        "status": Event.Status.PUBLISHED,
    }
    response = api_client.post(reverse("event-list"), payload, format="json")
    assert response.status_code == status.HTTP_201_CREATED
    assert Event.objects.filter(title="Created Through API").exists()
    assert response.data["created_by"] == admin.pk


def test_event_detail_uses_slug(api_client, event):
    response = api_client.get(
        reverse("event-detail", kwargs={"slug": event.slug})
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data["id"] == str(event.pk)
