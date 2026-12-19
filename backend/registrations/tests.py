from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from events.models import Event
from registrations.models import Registration


class RegistrationCapacityAndWaitlistTests(APITestCase):
    def setUp(self):
        now = timezone.now()
        self.admin = User.objects.create_user(email="admin@example.com", password="testpass123", role=User.Role.ADMIN)
        self.student = User.objects.create_user(email="student@example.com", password="testpass123", role=User.Role.STUDENT)
        self.waitlisted_student = User.objects.create_user(email="waitlisted@example.com", password="testpass123", role=User.Role.STUDENT)
        self.event = Event.objects.create(
            title="Review Test", description="Test event", venue="Campus",
            starts_at=now + timedelta(days=3), ends_at=now + timedelta(days=3, hours=2),
            registration_opens_at=now - timedelta(days=1),
            registration_closes_at=now + timedelta(days=2), capacity=1,
            status=Event.Status.PUBLISHED, created_by=self.admin,
        )
        self.pending = Registration.objects.create(event=self.event, student=self.student, status=Registration.Status.PENDING)

    def test_approval_rejected_when_capacity_is_already_full(self):
        Registration.objects.create(event=self.event, student=self.waitlisted_student, status=Registration.Status.APPROVED)
        self.client.force_authenticate(self.admin)
        response = self.client.post(reverse("registration-review", kwargs={"pk": self.pending.pk}), {"status": Registration.Status.APPROVED}, format="json")
        self.assertEqual(response.status_code, 409)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Registration.Status.PENDING)

    def test_approval_allowed_when_capacity_available(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(reverse("registration-review", kwargs={"pk": self.pending.pk}), {"status": Registration.Status.APPROVED}, format="json")
        self.assertEqual(response.status_code, 200)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Registration.Status.APPROVED)

    def test_admin_can_manually_add_student_to_waitlist(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(reverse("event-waitlist", kwargs={"slug": self.event.slug}), {"student_id": str(self.waitlisted_student.pk), "answers": {}}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], Registration.Status.WAITLISTED)

    def test_student_cannot_add_themselves_to_waitlist(self):
        self.client.force_authenticate(self.student)
        response = self.client.post(reverse("event-waitlist", kwargs={"slug": self.event.slug}), {"student_id": str(self.student.pk)}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_admin_admits_waitlisted_student_directly_as_approved(self):
        waitlisted = Registration.objects.create(event=self.event, student=self.waitlisted_student, status=Registration.Status.WAITLISTED)
        self.client.force_authenticate(self.admin)
        response = self.client.post(reverse("registration-admit", kwargs={"pk": waitlisted.pk}), {}, format="json")
        self.assertEqual(response.status_code, 200)
        waitlisted.refresh_from_db()
        self.assertEqual(waitlisted.status, Registration.Status.APPROVED)

    def test_admin_cannot_admit_waitlisted_student_when_full(self):
        Registration.objects.create(event=self.event, student=self.student, status=Registration.Status.APPROVED)
        waitlisted = Registration.objects.create(event=self.event, student=self.waitlisted_student, status=Registration.Status.WAITLISTED)
        self.client.force_authenticate(self.admin)
        response = self.client.post(reverse("registration-admit", kwargs={"pk": waitlisted.pk}), {}, format="json")
        self.assertEqual(response.status_code, 409)
        waitlisted.refresh_from_db()
        self.assertEqual(waitlisted.status, Registration.Status.WAITLISTED)

    def test_admit_rejects_non_string_review_notes(self):
        waitlisted = Registration.objects.create(
            event=self.event,
            student=self.waitlisted_student,
            status=Registration.Status.WAITLISTED,
        )
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse("registration-admit", kwargs={"pk": waitlisted.pk}),
            {"review_notes": ["not", "a", "string"]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        waitlisted.refresh_from_db()
        self.assertEqual(waitlisted.status, Registration.Status.WAITLISTED)

    def test_cancelling_approved_registration_does_not_auto_promote_waitlist(self):
        self.pending.status = Registration.Status.APPROVED
        self.pending.save(update_fields=["status"])
        waitlisted = Registration.objects.create(event=self.event, student=self.waitlisted_student, status=Registration.Status.WAITLISTED)
        self.client.force_authenticate(self.student)
        response = self.client.post(reverse("registration-cancel", kwargs={"pk": self.pending.pk}), {}, format="json")
        self.assertEqual(response.status_code, 200)
        waitlisted.refresh_from_db()
        self.assertEqual(waitlisted.status, Registration.Status.WAITLISTED)

    def test_lowering_capacity_below_confirmed_count_blocks_more_approvals(self):
        self.event.capacity = 2
        self.event.save(update_fields=["capacity"])
        Registration.objects.create(
            event=self.event,
            student=self.waitlisted_student,
            status=Registration.Status.APPROVED,
        )
        self.event.capacity = 1
        self.event.save(update_fields=["capacity"])

        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse("registration-review", kwargs={"pk": self.pending.pk}),
            {"status": Registration.Status.APPROVED},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Registration.Status.PENDING)

    def test_admin_cannot_add_duplicate_waitlist_registration(self):
        Registration.objects.create(
            event=self.event,
            student=self.waitlisted_student,
            status=Registration.Status.WAITLISTED,
        )
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse("event-waitlist", kwargs={"slug": self.event.slug}),
            {"student_id": self.waitlisted_student.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
