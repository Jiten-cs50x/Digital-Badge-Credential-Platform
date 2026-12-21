from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from events.models import Event
from registrations.models import Registration


class EventCapacityTests(APITestCase):
    def setUp(self):
        now = timezone.now()
        self.admin = User.objects.create_user(email="admin@example.com", password="testpass123", role=User.Role.ADMIN)
        self.student = User.objects.create_user(email="student@example.com", password="testpass123", role=User.Role.STUDENT)
        self.other_student = User.objects.create_user(email="other@example.com", password="testpass123", role=User.Role.STUDENT)
        self.event = Event.objects.create(
            title="Capacity Test", description="Test event", venue="Campus",
            starts_at=now + timedelta(days=3), ends_at=now + timedelta(days=3, hours=2),
            registration_opens_at=now - timedelta(days=1),
            registration_closes_at=now + timedelta(days=2), capacity=1,
            status=Event.Status.PUBLISHED, created_by=self.admin,
        )

    def test_pending_registration_does_not_consume_capacity(self):
        Registration.objects.create(event=self.event, student=self.other_student, status=Registration.Status.PENDING)
        self.client.force_authenticate(self.student)
        response = self.client.post(reverse("event-register", kwargs={"slug": self.event.slug}), {"answers": {}}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], Registration.Status.PENDING)

    def test_student_registration_rejected_when_confirmed_capacity_full(self):
        Registration.objects.create(event=self.event, student=self.other_student, status=Registration.Status.APPROVED)
        self.client.force_authenticate(self.student)
        response = self.client.post(reverse("event-register", kwargs={"slug": self.event.slug}), {"answers": {}}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Registration.objects.filter(event=self.event, student=self.student).exists())

    def test_admin_can_change_capacity_through_event_patch(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch(reverse("event-detail", kwargs={"slug": self.event.slug}), {"capacity": 4}, format="json")
        self.assertEqual(response.status_code, 200)
        self.event.refresh_from_db()
        self.assertEqual(self.event.capacity, 4)

    def test_unlimited_capacity_allows_registration(self):
        self.event.capacity = None
        self.event.save(update_fields=["capacity"])
        Registration.objects.create(event=self.event, student=self.other_student, status=Registration.Status.APPROVED)
        self.client.force_authenticate(self.student)
        response = self.client.post(reverse("event-register", kwargs={"slug": self.event.slug}), {"answers": {}}, format="json")
        self.assertEqual(response.status_code, 201)

    def test_zero_capacity_blocks_new_registration(self):
        self.event.capacity = 0
        self.event.save(update_fields=["capacity"])
        self.client.force_authenticate(self.student)
        response = self.client.post(
            reverse("event-register", kwargs={"slug": self.event.slug}),
            {"answers": {}},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
