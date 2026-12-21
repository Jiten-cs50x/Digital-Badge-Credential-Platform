from io import BytesIO
import json

import pytest
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status

from badges.models import BadgeTemplate, CertificateTemplate, EventBadge

pytestmark = pytest.mark.django_db


def template_payload(name="Participation"):
    return {
        "name": name,
        "description": "Recognises event participation.",
        "image_url": "https://example.com/badge.png",
        "criteria": {"attendance": "present"},
    }


def test_admin_can_create_and_list_badge_templates(api_client, admin):
    api_client.force_authenticate(user=admin)

    create_response = api_client.post(
        reverse("badge-template-list"),
        template_payload(),
        format="json",
    )

    assert create_response.status_code == status.HTTP_201_CREATED
    assert create_response.data["created_by"] == admin.pk
    assert BadgeTemplate.objects.filter(name="Participation").exists()

    list_response = api_client.get(reverse("badge-template-list"))
    assert list_response.status_code == status.HTTP_200_OK
    assert list_response.data["count"] == 1
    assert len(list_response.data["results"]) == 1


def test_student_cannot_manage_badge_templates(api_client, student):
    api_client.force_authenticate(user=student)

    response = api_client.post(
        reverse("badge-template-list"),
        template_payload(),
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert BadgeTemplate.objects.count() == 0


def test_unauthenticated_user_cannot_list_badge_templates(api_client):
    response = api_client.get(reverse("badge-template-list"))
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_admin_can_update_and_deactivate_template(api_client, admin):
    template = BadgeTemplate.objects.create(
        name="Old Name",
        created_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.patch(
        reverse("badge-template-detail", kwargs={"pk": template.pk}),
        {"name": "Updated Name", "is_active": False},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    template.refresh_from_db()
    assert template.name == "Updated Name"
    assert template.is_active is False


def test_admin_can_assign_template_to_event(api_client, admin, event):
    template = BadgeTemplate.objects.create(
        name="Participation",
        created_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("event-badge-list", kwargs={"event_slug": event.slug}),
        {
            "badge_template": str(template.pk),
            "eligibility_rules": {"attendance": "PRESENT"},
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert str(response.data["event"]) == str(event.pk)
    assert response.data["badge_template_name"] == "Participation"
    assert EventBadge.objects.filter(event=event, badge_template=template).exists()


def test_admin_can_list_badges_assigned_to_event(api_client, admin, event):
    template = BadgeTemplate.objects.create(
        name="Winner",
        created_by=admin,
    )
    event_badge = EventBadge.objects.create(
        event=event,
        badge_template=template,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.get(
        reverse("event-badge-list", kwargs={"event_slug": event.slug})
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    assert response.data["results"][0]["id"] == str(event_badge.pk)


def test_inactive_template_cannot_be_assigned(api_client, admin, event):
    template = BadgeTemplate.objects.create(
        name="Inactive",
        created_by=admin,
        is_active=False,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("event-badge-list", kwargs={"event_slug": event.slug}),
        {"badge_template": str(template.pk)},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert EventBadge.objects.count() == 0


def test_duplicate_template_assignment_is_rejected(api_client, admin, event):
    template = BadgeTemplate.objects.create(
        name="Unique Assignment",
        created_by=admin,
    )
    EventBadge.objects.create(event=event, badge_template=template)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("event-badge-list", kwargs={"event_slug": event.slug}),
        {"badge_template": str(template.pk)},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert EventBadge.objects.filter(event=event, badge_template=template).count() == 1


def test_student_cannot_assign_badges_to_event(api_client, student, event, admin):
    template = BadgeTemplate.objects.create(
        name="Student Restricted",
        created_by=admin,
    )
    api_client.force_authenticate(user=student)

    response = api_client.post(
        reverse("event-badge-list", kwargs={"event_slug": event.slug}),
        {"badge_template": str(template.pk)},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert EventBadge.objects.count() == 0


def test_admin_can_deactivate_event_badge_assignment(api_client, admin, event):
    template = BadgeTemplate.objects.create(
        name="Event Assignment Deactivation",
        created_by=admin,
    )
    event_badge = EventBadge.objects.create(
        event=event,
        badge_template=template,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.patch(
        reverse(
            "event-badge-detail",
            kwargs={"event_slug": event.slug, "pk": event_badge.pk},
        ),
        {"is_active": False},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    event_badge.refresh_from_db()
    assert event_badge.is_active is False


def make_certificate_image(name="certificate.png", image_format="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (1200, 800), "white").save(buffer, format=image_format)
    content_type = "image/png" if image_format == "PNG" else "image/jpeg"
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


def test_admin_can_upload_certificate_template(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("certificate-template-list"),
        {
            "name": "Standard Certificate",
            "description": "Landscape event certificate.",
            "background_image": make_certificate_image(),
            "field_positions": json.dumps({
                "student_name": {"x": 50, "y": 48, "font_size": 40},
                "event_title": {"x": 50, "y": 65},
            }),
        },
        format="multipart",
    )

    assert response.status_code == status.HTTP_201_CREATED
    template = CertificateTemplate.objects.get(name="Standard Certificate")
    assert template.created_by == admin
    assert template.background_image.name.endswith(".png")
    assert response.data["field_positions"]["student_name"]["x"] == 50


def test_student_cannot_upload_certificate_template(api_client, student):
    api_client.force_authenticate(user=student)

    response = api_client.post(
        reverse("certificate-template-list"),
        {"name": "Not Allowed", "background_image": make_certificate_image()},
        format="multipart",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert CertificateTemplate.objects.count() == 0


def test_certificate_template_rejects_invalid_field_coordinates(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("certificate-template-list"),
        {
            "name": "Invalid Layout",
            "background_image": make_certificate_image(),
            "field_positions": json.dumps({"student_name": {"x": 140, "y": 50}}),
        },
        format="multipart",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert CertificateTemplate.objects.count() == 0


def test_event_badge_can_be_assigned_a_certificate_template(api_client, admin, event):
    badge_template = BadgeTemplate.objects.create(name="Achievement", created_by=admin)
    certificate_template = CertificateTemplate.objects.create(
        name="Event Certificate",
        created_by=admin,
        background_image=make_certificate_image(),
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("event-badge-list", kwargs={"event_slug": event.slug}),
        {
            "badge_template": str(badge_template.pk),
            "certificate_template": str(certificate_template.pk),
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert str(response.data["certificate_template"]) == str(certificate_template.pk)
    assert EventBadge.objects.get().certificate_template == certificate_template



def test_admin_can_preview_certificate_template_without_creating_records(api_client, admin):
    template = CertificateTemplate.objects.create(
        name="Preview Template",
        created_by=admin,
        background_image=make_certificate_image(),
    )
    api_client.force_authenticate(user=admin)

    response = api_client.get(
        reverse("certificate-template-preview", kwargs={"pk": template.pk})
    )

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"].startswith("inline;")
    assert response.content.startswith(b"%PDF")
    assert CertificateTemplate.objects.count() == 1


def test_student_cannot_preview_certificate_template(api_client, admin, student):
    template = CertificateTemplate.objects.create(
        name="Restricted Preview",
        created_by=admin,
        background_image=make_certificate_image(),
    )
    api_client.force_authenticate(user=student)

    response = api_client.get(
        reverse("certificate-template-preview", kwargs={"pk": template.pk})
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
