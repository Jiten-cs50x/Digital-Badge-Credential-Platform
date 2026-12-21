from datetime import date

from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User
from badges.models import Organisation, OrganisationRoleCredential


class OrganisationRoleCredentialAPITests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="role-api-admin@example.com",
            password="testpass123",
            role=User.Role.ADMIN,
        )
        self.student = User.objects.create_user(
            email="role-api-student@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
            first_name="Asha",
            last_name="Patil",
        )
        self.organisation = Organisation.objects.create(
            name="The Software Society",
            slug="the-software-society",
            institution="KLS VDIT",
            created_by=self.admin,
        )

    def test_admin_can_issue_month_precision_ongoing_credential(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse(
                "organisation-role-credential-list-create",
                kwargs={"organisation_slug": self.organisation.slug},
            ),
            {
                "recipient_id": str(self.student.pk),
                "role_title": "President",
                "start_date": "2026-07-01",
                "start_date_precision": "MONTH",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["snapshot"]["tenure_start"], "July 2026")
        self.assertEqual(response.data["snapshot"]["tenure_end"], "Present")
        self.assertEqual(response.data["snapshot"]["recipient"], "Asha Patil")
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, User.Role.STUDENT)

    def test_student_cannot_issue_or_revoke_credentials(self):
        credential = OrganisationRoleCredential.objects.create(
            organisation=self.organisation,
            recipient=self.student,
            role_title="President",
            start_date=date(2026, 7, 1),
            start_date_precision="MONTH",
            issued_by=self.admin,
            snapshot={"role_title": "President"},
        )
        self.client.force_authenticate(self.student)
        issue_response = self.client.post(
            reverse(
                "organisation-role-credential-list-create",
                kwargs={"organisation_slug": self.organisation.slug},
            ),
            {
                "recipient_id": str(self.student.pk),
                "role_title": "President",
                "start_date": "2026-07-01",
                "start_date_precision": "MONTH",
            },
            format="json",
        )
        revoke_response = self.client.post(
            reverse(
                "organisation-role-credential-revoke",
                kwargs={"credential_id": credential.pk},
            ),
            {"reason": "Test"},
            format="json",
        )
        self.assertEqual(issue_response.status_code, 403)
        self.assertEqual(revoke_response.status_code, 403)

    def test_month_precision_requires_first_day_of_month(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse(
                "organisation-role-credential-list-create",
                kwargs={"organisation_slug": self.organisation.slug},
            ),
            {
                "recipient_id": str(self.student.pk),
                "role_title": "President",
                "start_date": "2026-07-15",
                "start_date_precision": "MONTH",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_public_verification_and_revocation_preserve_record(self):
        self.client.force_authenticate(self.admin)
        issue = self.client.post(
            reverse(
                "organisation-role-credential-list-create",
                kwargs={"organisation_slug": self.organisation.slug},
            ),
            {
                "recipient_id": str(self.student.pk),
                "role_title": "President",
                "start_date": "2026-07-01",
                "start_date_precision": "MONTH",
            },
            format="json",
        )
        self.assertEqual(issue.status_code, 201, issue.data)
        credential_id = issue.data["id"]
        public_id = issue.data["public_id"]

        public_url = reverse(
            "public-organisation-role-credential-verification",
            kwargs={"public_id": public_id},
        )
        self.client.force_authenticate(user=None)
        valid_response = self.client.get(public_url)
        self.assertEqual(valid_response.status_code, 200)
        self.assertTrue(valid_response.data["is_valid"])

        self.client.force_authenticate(self.admin)
        revoke_response = self.client.post(
            reverse(
                "organisation-role-credential-revoke",
                kwargs={"credential_id": credential_id},
            ),
            {"reason": "Issued in error."},
            format="json",
        )
        self.assertEqual(revoke_response.status_code, 200, revoke_response.data)

        self.client.force_authenticate(user=None)
        revoked_response = self.client.get(public_url)
        self.assertEqual(revoked_response.status_code, 200)
        self.assertFalse(revoked_response.data["is_valid"])
        self.assertTrue(
            OrganisationRoleCredential.objects.filter(pk=credential_id).exists()
        )

    def test_user_can_only_list_own_organisation_credentials(self):
        own = OrganisationRoleCredential.objects.create(
            organisation=self.organisation,
            recipient=self.student,
            role_title="President",
            start_date=date(2026, 7, 1),
            start_date_precision="MONTH",
            issued_by=self.admin,
            snapshot={"role_title": "President"},
        )
        other = User.objects.create_user(
            email="other-role-api-student@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        OrganisationRoleCredential.objects.create(
            organisation=self.organisation,
            recipient=other,
            role_title="Secretary",
            start_date=date(2026, 7, 1),
            start_date_precision="MONTH",
            issued_by=self.admin,
            snapshot={"role_title": "Secretary"},
        )
        self.client.force_authenticate(self.student)
        response = self.client.get(reverse("my-organisation-role-credentials"))
        self.assertEqual(response.status_code, 200)
        results = response.data.get("results", response.data)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(own.pk))
