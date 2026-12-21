from datetime import date
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from badges.models import Organisation, OrganisationRoleCredential


class OrganisationRoleCredentialModelTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="organisation-admin@example.com",
            password="testpass123",
            role=User.Role.ADMIN,
        )
        self.student = User.objects.create_user(
            email="organisation-member@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        self.organisation = Organisation.objects.create(
            name="The Software Society",
            slug="the-software-society",
            institution="KLS VDIT",
            created_by=self.admin,
        )

    def create_president_credential(self, **overrides):
        values = {
            "organisation": self.organisation,
            "recipient": self.student,
            "role_title": "President",
            "start_date": date(2026, 7, 1),
            "start_date_precision": OrganisationRoleCredential.DatePrecision.MONTH,
            "end_date": None,
            "issued_by": self.admin,
            "snapshot": {
                "organisation": "The Software Society",
                "role_title": "President",
                "start_date": "2026-07",
                "start_date_precision": "MONTH",
                "end_date": None,
            },
        }
        values.update(overrides)
        return OrganisationRoleCredential.objects.create(**values)

    def test_backdated_month_precision_tenure_can_be_recorded(self):
        credential = self.create_president_credential()

        self.assertEqual(credential.start_date, date(2026, 7, 1))
        self.assertEqual(
            credential.start_date_precision,
            OrganisationRoleCredential.DatePrecision.MONTH,
        )
        self.assertIsNone(credential.end_date)
        self.assertTrue(credential.is_current)

    def test_credential_does_not_change_platform_account_role(self):
        self.assertEqual(self.student.role, User.Role.STUDENT)

        self.create_president_credential()

        self.student.refresh_from_db()
        self.assertEqual(self.student.role, User.Role.STUDENT)

    def test_multiple_organisational_roles_can_be_held_by_one_user(self):
        self.create_president_credential()
        second_org = Organisation.objects.create(
            name="Robotics Club",
            slug="robotics-club",
            created_by=self.admin,
        )
        OrganisationRoleCredential.objects.create(
            organisation=second_org,
            recipient=self.student,
            role_title="Technical Lead",
            start_date=date(2026, 8, 1),
            start_date_precision=OrganisationRoleCredential.DatePrecision.MONTH,
            issued_by=self.admin,
            snapshot={"role_title": "Technical Lead"},
        )

        self.assertEqual(
            OrganisationRoleCredential.objects.filter(recipient=self.student).count(),
            2,
        )

    def test_completed_tenure_is_preserved_as_historical_credential(self):
        credential = self.create_president_credential(
            end_date=date(2026, 12, 1),
            end_date_precision=OrganisationRoleCredential.DatePrecision.MONTH,
        )

        self.assertFalse(credential.is_current)
        self.assertTrue(
            OrganisationRoleCredential.objects.filter(pk=credential.pk).exists()
        )

    def test_end_date_cannot_precede_start_date(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_president_credential(end_date=date(2026, 6, 30))

    def test_public_identifier_must_be_unique(self):
        first = self.create_president_credential()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_president_credential(public_id=first.public_id)

    def test_revocation_does_not_change_platform_account_role(self):
        credential = self.create_president_credential()
        credential.is_revoked = True
        credential.revoked_by = self.admin
        credential.revocation_reason = "Issued in error."
        credential.save(update_fields=[
            "is_revoked", "revoked_by", "revocation_reason"
        ])

        self.student.refresh_from_db()
        credential.refresh_from_db()
        self.assertEqual(self.student.role, User.Role.STUDENT)
        self.assertTrue(credential.is_revoked)
