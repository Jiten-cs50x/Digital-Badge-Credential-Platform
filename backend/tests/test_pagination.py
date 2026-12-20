from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from events.models import Event
from registrations.models import Registration


class CollectionPaginationTests(APITestCase):
    def setUp(self):
        now = timezone.now()
        self.admin = User.objects.create_user(
            email="pagination-admin@example.com",
            password="testpass123",
            role=User.Role.ADMIN,
        )
        self.student = User.objects.create_user(
            email="pagination-student@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        self.event = Event.objects.create(
            title="Pagination Event",
            description="Pagination test event",
            venue="Campus",
            starts_at=now + timedelta(days=3),
            ends_at=now + timedelta(days=3, hours=2),
            registration_opens_at=now - timedelta(days=1),
            registration_closes_at=now + timedelta(days=2),
            status=Event.Status.PUBLISHED,
            created_by=self.admin,
        )

    def test_event_list_returns_standard_paginated_response(self):
        for index in range(23):
            Event.objects.create(
                title=f"Pagination Event {index}",
                description="Pagination test event",
                venue="Campus",
                starts_at=self.event.starts_at,
                ends_at=self.event.ends_at,
                registration_opens_at=self.event.registration_opens_at,
                registration_closes_at=self.event.registration_closes_at,
                status=Event.Status.PUBLISHED,
                created_by=self.admin,
            )

        response = self.client.get(reverse("event-list"), {"page_size": 5})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 24)
        self.assertEqual(len(response.data["results"]), 5)
        self.assertIsNotNone(response.data["next"])
        self.assertIsNone(response.data["previous"])

        second_page = self.client.get(
            reverse("event-list"),
            {"page": 2, "page_size": 5},
        )
        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(len(second_page.data["results"]), 5)
        self.assertIsNotNone(second_page.data["previous"])

    def test_registration_list_is_paginated_and_keeps_admin_scope(self):
        for index in range(23):
            student = User.objects.create_user(
                email=f"pagination-user-{index}@example.com",
                password="testpass123",
                role=User.Role.STUDENT,
            )
            Registration.objects.create(
                event=self.event,
                student=student,
                status=Registration.Status.PENDING,
            )

        self.client.force_authenticate(self.admin)
        response = self.client.get(
            reverse("registration-list"),
            {"page_size": 5},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 23)
        self.assertEqual(len(response.data["results"]), 5)
        self.assertIsNotNone(response.data["next"])

    def test_page_size_is_capped_at_configured_maximum(self):
        for index in range(23):
            Event.objects.create(
                title=f"Maximum Page Event {index}",
                description="Pagination test event",
                venue="Campus",
                starts_at=self.event.starts_at,
                ends_at=self.event.ends_at,
                registration_opens_at=self.event.registration_opens_at,
                registration_closes_at=self.event.registration_closes_at,
                status=Event.Status.PUBLISHED,
                created_by=self.admin,
            )

        response = self.client.get(
            reverse("event-list"),
            {"page_size": 500},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 24)
