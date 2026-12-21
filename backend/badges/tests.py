from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from badges.models import BadgeAward, BadgeTemplate, Credential, EventBadge
from events.models import Event, EventScheduleHistory


class BadgeDatabaseModelTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.admin = User.objects.create_user(
            email="badge-admin@example.com",
            password="testpass123",
            role=User.Role.ADMIN,
        )
        self.student = User.objects.create_user(
            email="badge-student@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        self.event = Event.objects.create(
            title="Badge Model Test",
            description="Test event",
            venue="Campus",
            starts_at=now + timedelta(days=4),
            ends_at=now + timedelta(days=4, hours=2),
            registration_opens_at=now - timedelta(days=1),
            registration_closes_at=now + timedelta(days=3),
            created_by=self.admin,
        )

    def create_template(self, name):
        return BadgeTemplate.objects.create(name=name, created_by=self.admin)

    def test_student_can_receive_multiple_different_badges_for_one_event(self):
        participation = EventBadge.objects.create(
            event=self.event,
            badge_template=self.create_template("Participation"),
        )
        winner = EventBadge.objects.create(
            event=self.event,
            badge_template=self.create_template("Winner"),
        )

        first = BadgeAward.objects.create(
            event_badge=participation,
            student=self.student,
        )
        second = BadgeAward.objects.create(
            event_badge=winner,
            student=self.student,
        )

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(
            BadgeAward.objects.filter(student=self.student).count(),
            2,
        )

    def test_same_student_cannot_receive_same_event_badge_twice(self):
        event_badge = EventBadge.objects.create(
            event=self.event,
            badge_template=self.create_template("Innovation"),
        )
        BadgeAward.objects.create(event_badge=event_badge, student=self.student)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BadgeAward.objects.create(
                    event_badge=event_badge,
                    student=self.student,
                )

    def test_same_template_cannot_be_attached_twice_to_one_event(self):
        template = self.create_template("Leadership")
        EventBadge.objects.create(event=self.event, badge_template=template)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EventBadge.objects.create(
                    event=self.event,
                    badge_template=template,
                )

    def test_template_can_be_reused_for_another_event(self):
        template = self.create_template("Community Builder")
        EventBadge.objects.create(event=self.event, badge_template=template)

        second_event = Event.objects.create(
            title="Second Badge Event",
            description="Another test event",
            venue="Campus",
            starts_at=self.event.starts_at + timedelta(days=10),
            ends_at=self.event.ends_at + timedelta(days=10),
            registration_opens_at=self.event.registration_opens_at,
            registration_closes_at=self.event.registration_closes_at,
            created_by=self.admin,
        )
        EventBadge.objects.create(event=second_event, badge_template=template)

        self.assertEqual(template.event_badges.count(), 2)

    def test_award_can_have_only_one_active_credential_but_keeps_replacement_history(self):
        event_badge = EventBadge.objects.create(
            event=self.event,
            badge_template=self.create_template("Excellence"),
        )
        award = BadgeAward.objects.create(
            event_badge=event_badge,
            student=self.student,
            status=BadgeAward.Status.APPROVED,
            reviewed_by=self.admin,
            reviewed_at=timezone.now(),
        )
        original = Credential.objects.create(
            badge_award=award,
            snapshot={"student_name": "Badge Student"},
        )
        original.is_revoked = True
        original.revoked_at = timezone.now()
        original.revocation_reason = "Replaced."
        original.save(update_fields=["is_revoked", "revoked_at", "revocation_reason"])
        replacement = Credential.objects.create(
            badge_award=award,
            replaces=original,
            replacement_reason="Corrected student name.",
            issuance_method=Credential.IssuanceMethod.REISSUE,
            snapshot={"student_name": "Corrected Student"},
        )
        self.assertEqual(award.credentials.count(), 2)
        self.assertEqual(original.replacement, replacement)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Credential.objects.create(
                    badge_award=award,
                    public_id=uuid4(),
                    snapshot={"student_name": "Another active credential"},
                )

    def test_public_credential_identifier_must_be_unique(self):
        template = self.create_template("Unique ID")
        event_badge = EventBadge.objects.create(
            event=self.event,
            badge_template=template,
        )
        award_one = BadgeAward.objects.create(
            event_badge=event_badge,
            student=self.student,
            status=BadgeAward.Status.APPROVED,
        )
        other_student = User.objects.create_user(
            email="badge-student-two@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        award_two = BadgeAward.objects.create(
            event_badge=event_badge,
            student=other_student,
            status=BadgeAward.Status.APPROVED,
        )
        public_id = uuid4()
        Credential.objects.create(badge_award=award_one, public_id=public_id)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Credential.objects.create(
                    badge_award=award_two,
                    public_id=public_id,
                )

    def test_revocation_preserves_credential_and_award(self):
        event_badge = EventBadge.objects.create(
            event=self.event,
            badge_template=self.create_template("Revocable"),
        )
        award = BadgeAward.objects.create(
            event_badge=event_badge,
            student=self.student,
            status=BadgeAward.Status.APPROVED,
        )
        credential = Credential.objects.create(badge_award=award)
        credential.is_revoked = True
        credential.revoked_at = timezone.now()
        credential.revoked_by = self.admin
        credential.revocation_reason = "Issued in error."
        credential.save()

        credential.refresh_from_db()
        self.assertTrue(credential.is_revoked)
        self.assertTrue(BadgeAward.objects.filter(pk=award.pk).exists())
        self.assertTrue(Credential.objects.filter(pk=credential.pk).exists())


class EventScheduleHistoryModelTests(TestCase):
    def test_schedule_history_stores_previous_and_new_schedule(self):
        now = timezone.now()
        admin = User.objects.create_user(
            email="schedule-admin@example.com",
            password="testpass123",
            role=User.Role.ADMIN,
        )
        event = Event.objects.create(
            title="Schedule History Test",
            description="Test event",
            venue="Campus",
            starts_at=now + timedelta(days=5),
            ends_at=now + timedelta(days=5, hours=2),
            registration_opens_at=now,
            registration_closes_at=now + timedelta(days=4),
            created_by=admin,
        )
        new_start = event.starts_at + timedelta(days=2)
        new_end = event.ends_at + timedelta(days=2)

        history = EventScheduleHistory.objects.create(
            event=event,
            previous_starts_at=event.starts_at,
            previous_ends_at=event.ends_at,
            new_starts_at=new_start,
            new_ends_at=new_end,
            previous_registration_opens_at=event.registration_opens_at,
            previous_registration_closes_at=event.registration_closes_at,
            new_registration_opens_at=event.registration_opens_at,
            new_registration_closes_at=event.registration_closes_at + timedelta(days=2),
            reason="Venue availability changed.",
            changed_by=admin,
        )

        self.assertEqual(history.event, event)
        self.assertEqual(history.previous_starts_at, event.starts_at)
        self.assertEqual(history.new_starts_at, new_start)
        self.assertEqual(history.reason, "Venue availability changed.")
        self.assertEqual(event.schedule_history.count(), 1)
