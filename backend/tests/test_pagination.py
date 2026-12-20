from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from events.models import Event
from registrations.models import Registration, Team, TeamMembership
from payments.models import Payment, PaymentSubmission
from badges.models import BadgeAward, BadgeTemplate, EventBadge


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

    def test_event_filters_combine_status_search_and_start_date(self):
        matching = Event.objects.create(
            title="Advanced Robotics",
            description="Robotics workshop",
            venue="Innovation Hall",
            starts_at=self.event.starts_at + timedelta(days=1),
            ends_at=self.event.ends_at + timedelta(days=1),
            registration_opens_at=self.event.registration_opens_at,
            registration_closes_at=self.event.registration_closes_at,
            status=Event.Status.PUBLISHED,
            created_by=self.admin,
        )
        Event.objects.create(
            title="Advanced Robotics Draft",
            description="Draft event",
            venue="Innovation Hall",
            starts_at=matching.starts_at,
            ends_at=matching.ends_at,
            registration_opens_at=self.event.registration_opens_at,
            registration_closes_at=self.event.registration_closes_at,
            status=Event.Status.DRAFT,
            created_by=self.admin,
        )

        response = self.client.get(
            reverse("event-list"),
            {
                "status": Event.Status.PUBLISHED,
                "search": "Robotics",
                "starts_after": self.event.starts_at.isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(matching.pk))

    def test_event_filter_rejects_invalid_status(self):
        response = self.client.get(reverse("event-list"), {"status": "UNKNOWN"})
        self.assertEqual(response.status_code, 400)

    def test_registration_filters_by_status_event_and_submission_date(self):
        second_student = User.objects.create_user(
            email="pagination-filter-user@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        matching = Registration.objects.create(
            event=self.event,
            student=second_student,
            status=Registration.Status.APPROVED,
        )
        Registration.objects.create(
            event=self.event,
            student=self.student,
            status=Registration.Status.PENDING,
        )

        self.client.force_authenticate(self.admin)
        response = self.client.get(
            reverse("registration-list"),
            {
                "status": Registration.Status.APPROVED,
                "event": self.event.slug,
                "submitted_after": (matching.submitted_at - timedelta(minutes=1)).isoformat(),
                "page_size": 10,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(matching.pk))

    def test_student_registration_filters_never_expose_other_students(self):
        other_registration = Registration.objects.create(
            event=self.event,
            student=self.admin,
            status=Registration.Status.APPROVED,
        )
        own_registration = Registration.objects.create(
            event=self.event,
            student=self.student,
            status=Registration.Status.APPROVED,
        )

        self.client.force_authenticate(self.student)
        response = self.client.get(
            reverse("registration-list"),
            {"status": Registration.Status.APPROVED, "event": self.event.slug},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(own_registration.pk))
        self.assertNotEqual(response.data["results"][0]["id"], str(other_registration.pk))

    def test_registration_me_action_is_paginated(self):
        for index in range(3):
            student = User.objects.create_user(
                email=f"pagination-me-{index}@example.com",
                password="testpass123",
                role=User.Role.STUDENT,
            )
            Registration.objects.create(
                event=self.event,
                student=student,
                status=Registration.Status.PENDING,
            )
        Registration.objects.create(
            event=self.event,
            student=self.student,
            status=Registration.Status.PENDING,
        )

        self.client.force_authenticate(self.student)
        response = self.client.get(reverse("registration-me"), {"page_size": 1})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(len(response.data["results"]), 1)

    def test_team_filters_by_status_event_and_name(self):
        matching = Team.objects.create(
            event=self.event,
            name="Robotics Crew",
            leader=self.student,
            status=Team.Status.APPROVED,
        )
        Team.objects.create(
            event=self.event,
            name="Robotics Draft",
            leader=self.admin,
            status=Team.Status.DRAFT,
        )

        self.client.force_authenticate(self.admin)
        response = self.client.get(
            reverse("team-list"),
            {
                "status": Team.Status.APPROVED,
                "event": self.event.slug,
                "search": "Robotics",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(matching.pk))

    def test_team_filters_preserve_student_membership_scope(self):
        visible_team = Team.objects.create(
            event=self.event,
            name="My Team",
            leader=self.student,
            status=Team.Status.DRAFT,
        )
        hidden_team = Team.objects.create(
            event=self.event,
            name="Other Team",
            leader=self.admin,
            status=Team.Status.DRAFT,
        )
        TeamMembership.objects.create(
            team=visible_team,
            student=self.student,
            role=TeamMembership.Role.LEADER,
            status=TeamMembership.Status.ACCEPTED,
            invited_by=self.student,
        )
        TeamMembership.objects.create(
            team=hidden_team,
            student=self.admin,
            role=TeamMembership.Role.LEADER,
            status=TeamMembership.Status.ACCEPTED,
            invited_by=self.admin,
        )

        self.client.force_authenticate(self.student)
        response = self.client.get(
            reverse("team-list"),
            {"status": Team.Status.DRAFT, "search": "Team"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(visible_team.pk))

    def test_student_payment_list_is_paginated_and_filterable(self):
        own_payment = Payment.objects.create(
            registration=Registration.objects.create(
                event=self.event, student=self.student, status=Registration.Status.APPROVED
            ),
            amount_due=Decimal("250.00"),
        )
        other_student = User.objects.create_user(
            email="pagination-payment-other@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        Payment.objects.create(
            registration=Registration.objects.create(
                event=self.event, student=other_student, status=Registration.Status.APPROVED
            ),
            amount_due=Decimal("300.00"),
        )

        self.client.force_authenticate(self.student)
        response = self.client.get(
            reverse("my-payments"),
            {"status": Payment.Status.PENDING, "event": self.event.slug, "page_size": 1},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(own_payment.pk))

    def test_accounts_payment_queue_is_paginated_and_searchable(self):
        accounts = User.objects.create_user(
            email="pagination-accounts@example.com",
            password="testpass123",
            role=User.Role.ACCOUNTS,
        )
        for index in range(2):
            student = User.objects.create_user(
                email=f"pagination-payment-{index}@example.com",
                password="testpass123",
                role=User.Role.STUDENT,
            )
            registration = Registration.objects.create(
                event=self.event, student=student, status=Registration.Status.APPROVED
            )
            payment = Payment.objects.create(
                registration=registration, amount_due=Decimal("250.00")
            )
            PaymentSubmission.objects.create(
                payment=payment,
                utr=f"PAGINATIONUTR{index}",
                amount_paid=Decimal("250.00"),
                transaction_date=timezone.localdate(),
                payer_name=f"Pagination Payer {index}",
                receipt=SimpleUploadedFile(
                    f"pagination-receipt-{index}.png",
                    b"receipt",
                    content_type="image/png",
                ),
                submitted_by=student,
            )

        self.client.force_authenticate(accounts)
        response = self.client.get(
            reverse("accounts-payment-review-queue"),
            {"search": "pagination-1@example.com", "page_size": 1},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(len(response.data["results"]), 1)

    def test_badge_award_list_is_paginated_and_filterable(self):
        template = BadgeTemplate.objects.create(
            name="Pagination Badge", created_by=self.admin
        )
        event_badge = EventBadge.objects.create(
            event=self.event, badge_template=template
        )
        matching = BadgeAward.objects.create(
            event_badge=event_badge,
            student=self.student,
            status=BadgeAward.Status.APPROVED,
            category=BadgeAward.Category.WINNER,
        )
        other_student = User.objects.create_user(
            email="pagination-award-other@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        BadgeAward.objects.create(
            event_badge=event_badge,
            student=other_student,
            status=BadgeAward.Status.PENDING,
        )

        self.client.force_authenticate(self.admin)
        response = self.client.get(
            reverse(
                "event-badge-awards",
                kwargs={"event_slug": self.event.slug, "event_badge_id": event_badge.pk},
            ),
            {
                "status": BadgeAward.Status.APPROVED,
                "category": BadgeAward.Category.WINNER,
                "student": "pagination-student",
                "page_size": 1,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(matching.pk))

    def test_badge_award_list_rejects_invalid_status_filter(self):
        template = BadgeTemplate.objects.create(
            name="Invalid Filter Badge", created_by=self.admin
        )
        event_badge = EventBadge.objects.create(
            event=self.event, badge_template=template
        )
        self.client.force_authenticate(self.admin)

        response = self.client.get(
            reverse(
                "event-badge-awards",
                kwargs={"event_slug": self.event.slug, "event_badge_id": event_badge.pk},
            ),
            {"status": "UNKNOWN"},
        )

        self.assertEqual(response.status_code, 400)
