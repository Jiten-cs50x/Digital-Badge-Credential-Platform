from datetime import date
from io import BytesIO

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile

from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User
from badges.models import Organisation, OrganisationCertificateTemplate, OrganisationRoleCredential
from badges.serializers import OrganisationCertificateTemplateSerializer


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


    def _create_template(self, organisation=None):
        image_buffer = BytesIO()
        Image.new("RGB", (800, 600), "white").save(image_buffer, format="PNG")
        image_buffer.seek(0)
        template = OrganisationCertificateTemplate.objects.create(
            organisation=organisation or self.organisation,
            name="TSS Leadership Certificate",
            created_by=self.admin,
            background_image=SimpleUploadedFile("leadership.png", image_buffer.read(), content_type="image/png"),
            field_positions={
                "recipient_name": {"x": 50, "y": 40, "font_size": 30},
                "role_title": {"x": 50, "y": 52, "font_size": 24},
                "organisation_name": {"x": 50, "y": 62, "font_size": 20},
                "tenure_start": {"x": 50, "y": 72, "font_size": 16},
                "tenure_end": {"x": 50, "y": 78, "font_size": 16},
            },
        )
        self.addCleanup(template.background_image.delete, save=False)
        return template

    def test_admin_can_issue_role_credential_with_organisation_template_and_download_pdf(self):
        template = self._create_template()
        self.client.force_authenticate(self.admin)
        issue = self.client.post(
            reverse("organisation-role-credential-list-create", kwargs={"organisation_slug": self.organisation.slug}),
            {
                "recipient_id": str(self.student.pk),
                "role_title": "President",
                "start_date": "2026-07-01",
                "start_date_precision": "MONTH",
                "certificate_template_id": str(template.pk),
            },
            format="json",
        )
        self.assertEqual(issue.status_code, 201, issue.data)
        credential = OrganisationRoleCredential.objects.get(pk=issue.data["id"])
        self.assertEqual(credential.certificate_template_id, template.pk)
        self.assertEqual(credential.snapshot["certificate_template"], template.name)

        self.client.force_authenticate(self.student)
        download = self.client.get(reverse(
            "my-organisation-role-credential-certificate-download",
            kwargs={"credential_id": credential.pk},
        ))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Content-Type"], "application/pdf")
        self.assertTrue(download.content.startswith(b"%PDF"))

    def test_template_from_another_organisation_cannot_be_used(self):
        another = Organisation.objects.create(
            name="Another Society",
            slug="another-society",
            created_by=self.admin,
        )
        template = self._create_template(organisation=another)
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse("organisation-role-credential-list-create", kwargs={"organisation_slug": self.organisation.slug}),
            {
                "recipient_id": str(self.student.pk),
                "role_title": "President",
                "start_date": "2026-07-01",
                "start_date_precision": "MONTH",
                "certificate_template_id": str(template.pk),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_revoked_organisation_credential_cannot_download_pdf(self):
        template = self._create_template()
        credential = OrganisationRoleCredential.objects.create(
            organisation=self.organisation,
            recipient=self.student,
            certificate_template=template,
            role_title="President",
            start_date=date(2026, 7, 1),
            start_date_precision="MONTH",
            issued_by=self.admin,
            snapshot={"role_title": "President"},
            is_revoked=True,
        )
        self.client.force_authenticate(self.student)
        response = self.client.get(reverse(
            "my-organisation-role-credential-certificate-download",
            kwargs={"credential_id": credential.pk},
        ))
        self.assertEqual(response.status_code, 400)

    def test_template_design_cannot_be_changed_after_credential_issuance(self):
        template = self._create_template()
        OrganisationRoleCredential.objects.create(
            organisation=self.organisation,
            recipient=self.student,
            certificate_template=template,
            role_title="President",
            start_date=date(2026, 7, 1),
            start_date_precision="MONTH",
            issued_by=self.admin,
            snapshot={"role_title": "President"},
        )
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            reverse(
                "organisation-certificate-template-detail",
                kwargs={"organisation_slug": self.organisation.slug, "pk": template.pk},
            ),
            {"name": "Changed after issue"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)

    def test_template_rejects_non_string_alignment_without_server_error(self):
        image_buffer = BytesIO()
        Image.new("RGB", (800, 600), "white").save(image_buffer, format="PNG")
        image_buffer.seek(0)
        serializer = OrganisationCertificateTemplateSerializer(data={
            "name": "Invalid alignment",
            "background_image": SimpleUploadedFile(
                "invalid-alignment.png", image_buffer.read(), content_type="image/png"
            ),
            "field_positions": {
                "recipient_name": {"x": 50, "y": 40, "align": ["center"]}
            },
        })
        self.assertFalse(serializer.is_valid())
        self.assertIn("field_positions", serializer.errors)

    def test_only_credential_holder_can_download_certificate(self):
        template = self._create_template()
        credential = OrganisationRoleCredential.objects.create(
            organisation=self.organisation,
            recipient=self.student,
            certificate_template=template,
            role_title="President",
            start_date=date(2026, 7, 1),
            start_date_precision="MONTH",
            issued_by=self.admin,
            snapshot={"role_title": "President"},
        )
        another_student = User.objects.create_user(
            email="another-role-api-student@example.com",
            password="testpass123",
            role=User.Role.STUDENT,
        )
        self.client.force_authenticate(another_student)
        response = self.client.get(reverse(
            "my-organisation-role-credential-certificate-download",
            kwargs={"credential_id": credential.pk},
        ))
        self.assertEqual(response.status_code, 404)
