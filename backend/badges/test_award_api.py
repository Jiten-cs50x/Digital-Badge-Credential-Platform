from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from django.urls import reverse
from rest_framework import status

from badges.models import BadgeAward, BadgeTemplate, CertificateTemplate, Credential, EventBadge
from events.models import Event
from registrations.models import Attendance, Registration, Team, TeamMembership
from notifications.models import OutboundEmail

pytestmark = pytest.mark.django_db


def make_event_badge(event, admin, name="Participation", rules=None, active=True):
    template = BadgeTemplate.objects.create(name=name, created_by=admin)
    return EventBadge.objects.create(
        event=event,
        badge_template=template,
        eligibility_rules=rules or {},
        is_active=active,
    )


def award_url(event, event_badge):
    return reverse(
        "event-badge-awards",
        kwargs={"event_slug": event.slug, "event_badge_id": event_badge.pk},
    )


def generation_url(event, event_badge):
    return reverse(
        "event-badge-generate-attendance-awards",
        kwargs={"event_slug": event.slug, "event_badge_id": event_badge.pk},
    )


def test_admin_can_manually_nominate_approved_student(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        award_url(event, event_badge),
        {"student_id": student.pk, "eligibility_reason": "Selected by the event panel.", "category": BadgeAward.Category.WINNER},
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["source"] == BadgeAward.Source.MANUAL
    assert response.data["status"] == BadgeAward.Status.PENDING
    assert response.data["category"] == BadgeAward.Category.WINNER
    assert BadgeAward.objects.get().student == student


def test_manual_nomination_requires_approved_registration(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.PENDING)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        award_url(event, event_badge),
        {"student_id": student.pk},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 0


def test_manual_nomination_rejects_duplicate_award(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.APPROVED)
    BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        award_url(event, event_badge),
        {"student_id": student.pk},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 1


def test_student_cannot_create_or_list_awards(
    api_client, student, admin, event, another_student, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(another_student, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=student)

    create_response = api_client.post(
        award_url(event, event_badge),
        {"student_id": another_student.pk},
        format="json",
    )
    list_response = api_client.get(award_url(event, event_badge))

    assert create_response.status_code == status.HTTP_403_FORBIDDEN
    assert list_response.status_code == status.HTTP_403_FORBIDDEN
    assert BadgeAward.objects.count() == 0


def test_attendance_generation_creates_pending_awards_only_for_present_students(
    api_client, admin, event, make_registration, make_user
):
    event_badge = make_event_badge(event, admin, rules={"attendance": "PRESENT"})
    present = make_user("present-award@example.com")
    absent = make_user("absent-award@example.com")
    pending = make_user("pending-award@example.com")

    present_registration = make_registration(present, status=Registration.Status.APPROVED)
    absent_registration = make_registration(absent, status=Registration.Status.APPROVED)
    make_registration(pending, status=Registration.Status.PENDING)

    Attendance.objects.create(
        registration=present_registration,
        status=Attendance.Status.PRESENT,
        marked_by=admin,
    )
    Attendance.objects.create(
        registration=absent_registration,
        status=Attendance.Status.ABSENT,
        marked_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["created_count"] == 1
    award = BadgeAward.objects.get()
    assert award.student == present
    assert award.status == BadgeAward.Status.PENDING
    assert award.source == BadgeAward.Source.ATTENDANCE
    assert not BadgeAward.objects.filter(student__in=[absent, pending]).exists()


def test_attendance_generation_is_idempotent(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    registration = make_registration(student, status=Registration.Status.APPROVED)
    Attendance.objects.create(
        registration=registration,
        status=Attendance.Status.PRESENT,
        marked_by=admin,
    )
    api_client.force_authenticate(user=admin)
    url = generation_url(event, event_badge)

    first_response = api_client.post(url, {}, format="json")
    second_response = api_client.post(url, {}, format="json")

    assert first_response.data["created_count"] == 1
    assert second_response.data["created_count"] == 0
    assert second_response.data["already_awarded_count"] == 1
    assert BadgeAward.objects.count() == 1


def test_attendance_generation_uses_configured_attendance_status(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin, rules={"attendance": "EXCUSED"})
    registration = make_registration(student, status=Registration.Status.APPROVED)
    Attendance.objects.create(
        registration=registration,
        status=Attendance.Status.EXCUSED,
        marked_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["created_count"] == 1
    assert BadgeAward.objects.get().student == student


def test_attendance_generation_rejects_invalid_criterion(
    api_client, admin, event
):
    event_badge = make_event_badge(event, admin, rules={"attendance": "LATE"})
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 0


def test_attendance_generation_rejects_inactive_event_badge(
    api_client, admin, event
):
    event_badge = make_event_badge(event, admin, active=False)
    api_client.force_authenticate(user=admin)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert BadgeAward.objects.count() == 0


def test_student_cannot_generate_attendance_awards(api_client, student, admin, event):
    event_badge = make_event_badge(event, admin)
    api_client.force_authenticate(user=student)

    response = api_client.post(generation_url(event, event_badge), {}, format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert BadgeAward.objects.count() == 0



def review_url(award):
    return reverse("badge-award-review", kwargs={"award_id": award.pk})


def bulk_review_url():
    return reverse("badge-award-bulk-review")


def test_admin_can_approve_pending_award_and_records_review(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.APPROVED)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        review_url(award),
        {"status": BadgeAward.Status.APPROVED, "review_notes": "Verified."},
        format="json",
    )

    award.refresh_from_db()
    assert response.status_code == status.HTTP_200_OK
    assert award.status == BadgeAward.Status.APPROVED
    assert award.reviewed_by == admin
    assert award.reviewed_at is not None
    assert award.review_notes == "Verified."


def test_admin_can_reject_pending_award(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        review_url(award),
        {"status": BadgeAward.Status.REJECTED},
        format="json",
    )

    award.refresh_from_db()
    assert response.status_code == status.HTTP_200_OK
    assert award.status == BadgeAward.Status.REJECTED
    assert award.reviewed_by == admin
    assert award.reviewed_at is not None


def test_student_cannot_review_award(api_client, student, admin, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=student)

    response = api_client.post(
        review_url(award),
        {"status": BadgeAward.Status.APPROVED},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    award.refresh_from_db()
    assert award.status == BadgeAward.Status.PENDING


def test_unauthenticated_user_cannot_review_award(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student)

    response = api_client.post(
        review_url(award),
        {"status": BadgeAward.Status.APPROVED},
        format="json",
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    award.refresh_from_db()
    assert award.status == BadgeAward.Status.PENDING


def test_review_rejects_invalid_status(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        review_url(award),
        {"status": "PENDING"},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    award.refresh_from_db()
    assert award.status == BadgeAward.Status.PENDING


def test_review_rejects_already_reviewed_award(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.REJECTED,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        review_url(award),
        {"status": BadgeAward.Status.APPROVED},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    award.refresh_from_db()
    assert award.status == BadgeAward.Status.REJECTED


def test_admin_can_bulk_approve_pending_awards(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    awards = [
        BadgeAward.objects.create(event_badge=event_badge, student=student),
        BadgeAward.objects.create(event_badge=event_badge, student=another_student),
    ]
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_review_url(),
        {
            "award_ids": [str(award.pk) for award in awards],
            "status": BadgeAward.Status.APPROVED,
            "review_notes": "Batch verified.",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["reviewed_count"] == 2
    for award in awards:
        award.refresh_from_db()
        assert award.status == BadgeAward.Status.APPROVED
        assert award.reviewed_by == admin
        assert award.reviewed_at is not None
        assert award.review_notes == "Batch verified."


def test_admin_can_bulk_reject_pending_awards(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    awards = [
        BadgeAward.objects.create(event_badge=event_badge, student=student),
        BadgeAward.objects.create(event_badge=event_badge, student=another_student),
    ]
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_review_url(),
        {
            "award_ids": [str(award.pk) for award in awards],
            "status": BadgeAward.Status.REJECTED,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["reviewed_count"] == 2
    assert all(
        BadgeAward.objects.get(pk=award.pk).status == BadgeAward.Status.REJECTED
        for award in awards
    )


def test_bulk_review_is_atomic_when_one_award_is_already_reviewed(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    pending = BadgeAward.objects.create(event_badge=event_badge, student=student)
    rejected = BadgeAward.objects.create(
        event_badge=event_badge,
        student=another_student,
        status=BadgeAward.Status.REJECTED,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_review_url(),
        {
            "award_ids": [str(pending.pk), str(rejected.pk)],
            "status": BadgeAward.Status.APPROVED,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    pending.refresh_from_db()
    rejected.refresh_from_db()
    assert pending.status == BadgeAward.Status.PENDING
    assert rejected.status == BadgeAward.Status.REJECTED
    assert pending.reviewed_at is None


def test_bulk_review_rejects_unknown_award_id_without_changes(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_review_url(),
        {
            "award_ids": [str(award.pk), "00000000-0000-0000-0000-000000000000"],
            "status": BadgeAward.Status.APPROVED,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    award.refresh_from_db()
    assert award.status == BadgeAward.Status.PENDING


def test_bulk_review_rejects_duplicate_ids(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_review_url(),
        {
            "award_ids": [str(award.pk), str(award.pk)],
            "status": BadgeAward.Status.APPROVED,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    award.refresh_from_db()
    assert award.status == BadgeAward.Status.PENDING


def test_bulk_review_rejects_empty_award_list(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_review_url(),
        {"award_ids": [], "status": BadgeAward.Status.APPROVED},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST


def test_student_cannot_bulk_review_awards(
    api_client, student, admin, another_student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=another_student)
    api_client.force_authenticate(user=student)

    response = api_client.post(
        bulk_review_url(),
        {
            "award_ids": [str(award.pk)],
            "status": BadgeAward.Status.APPROVED,
        },
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    award.refresh_from_db()
    assert award.status == BadgeAward.Status.PENDING



def credential_issue_url(award):
    return reverse("badge-award-issue-credential", kwargs={"award_id": award.pk})


def manual_credential_issue_url(event, event_badge):
    return reverse(
        "manual-credential-issue",
        kwargs={"event_slug": event.slug, "event_badge_id": event_badge.pk},
    )


def test_admin_can_directly_issue_manual_credential_to_approved_registrant(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin, name="Special Recognition")
    make_registration(student, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        manual_credential_issue_url(event, event_badge),
        {
            "student_id": student.pk,
            "category": BadgeAward.Category.WINNER,
            "reason": "Recognized by the event committee.",
        },
        format="json",
    )

    assert response.status_code == status.HTTP_201_CREATED
    award = BadgeAward.objects.get(event_badge=event_badge, student=student)
    credential = Credential.objects.get(badge_award=award)
    assert award.status == BadgeAward.Status.APPROVED
    assert award.source == BadgeAward.Source.MANUAL
    assert award.category == BadgeAward.Category.WINNER
    assert award.reviewed_by == admin
    assert credential.issued_by == admin
    assert credential.issuance_method == Credential.IssuanceMethod.MANUAL
    assert credential.snapshot["award_category"] == "Winner"


def test_manual_credential_issue_requires_approved_registration(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.PENDING)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        manual_credential_issue_url(event, event_badge),
        {"student_id": student.pk},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not BadgeAward.objects.filter(event_badge=event_badge).exists()
    assert Credential.objects.count() == 0


def test_manual_credential_issue_is_idempotent(
    api_client, admin, student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(student, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)
    url = manual_credential_issue_url(event, event_badge)
    payload = {"student_id": student.pk}

    first = api_client.post(url, payload, format="json")
    second = api_client.post(url, payload, format="json")

    assert first.status_code == status.HTTP_201_CREATED
    assert second.status_code == status.HTTP_200_OK
    assert first.data["public_id"] == second.data["public_id"]
    assert BadgeAward.objects.filter(event_badge=event_badge, student=student).count() == 1
    assert Credential.objects.count() == 1


def test_student_cannot_directly_issue_manual_credentials(
    api_client, student, another_student, admin, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    make_registration(another_student, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=student)

    response = api_client.post(
        manual_credential_issue_url(event, event_badge),
        {"student_id": another_student.pk},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not BadgeAward.objects.exists()
    assert not Credential.objects.exists()


def test_admin_can_issue_credential_for_approved_award(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin, name="Outstanding Contributor")
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
        reviewed_by=admin,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(credential_issue_url(award), {}, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    credential = Credential.objects.get(badge_award=award)
    assert response.data["public_id"] == str(credential.public_id)
    assert credential.snapshot["badge_name"] == "Outstanding Contributor"
    assert credential.snapshot["event_title"] == event.title
    assert credential.snapshot["student_name"] == (student.get_full_name().strip() or "Student")
    assert credential.snapshot["issued_at"] == credential.issued_at.isoformat()
    assert credential.issued_by == admin
    assert credential.issuance_method == Credential.IssuanceMethod.AWARD
    assert response.data["issued_by"] == admin.pk
    assert response.data["issuance_method"] == Credential.IssuanceMethod.AWARD
    notification = OutboundEmail.objects.get(recipient=student.email)
    assert "credential issued" in notification.subject.lower()


@pytest.mark.parametrize(
    "award_status",
    [BadgeAward.Status.PENDING, BadgeAward.Status.REJECTED],
)
def test_credential_cannot_be_issued_for_pending_or_rejected_award(
    api_client, admin, student, event, award_status
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=award_status,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(credential_issue_url(award), {}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not Credential.objects.filter(badge_award=award).exists()


def test_credential_issuance_is_idempotent(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    api_client.force_authenticate(user=admin)

    first = api_client.post(credential_issue_url(award), {}, format="json")
    second = api_client.post(credential_issue_url(award), {}, format="json")

    assert first.status_code == status.HTTP_201_CREATED
    assert second.status_code == status.HTTP_200_OK
    assert first.data["public_id"] == second.data["public_id"]
    assert Credential.objects.filter(badge_award=award).count() == 1


def test_student_cannot_issue_credentials(
    api_client, student, another_student, admin, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=another_student,
        status=BadgeAward.Status.APPROVED,
    )
    api_client.force_authenticate(user=student)

    response = api_client.post(credential_issue_url(award), {}, format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not Credential.objects.filter(badge_award=award).exists()


def test_unauthenticated_user_cannot_issue_credentials(
    api_client, student, admin, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )

    response = api_client.post(credential_issue_url(award), {}, format="json")

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert not Credential.objects.filter(badge_award=award).exists()


def test_student_can_list_only_their_own_credentials(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    own_award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    other_award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=another_student,
        status=BadgeAward.Status.APPROVED,
    )
    own_credential = Credential.objects.create(badge_award=own_award)
    Credential.objects.create(badge_award=other_award)
    api_client.force_authenticate(user=student)

    response = api_client.get(reverse("my-credentials"))

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 1
    assert len(response.data["results"]) == 1
    assert response.data["results"][0]["id"] == str(own_credential.pk)


def test_public_verification_returns_valid_credential_without_login(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin, name="Verified Achievement")
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(
        badge_award=award,
        snapshot={"student_name": "Test Student", "badge_name": "Verified Achievement"},
    )

    response = api_client.get(
        reverse(
            "public-credential-verification",
            kwargs={"public_id": credential.public_id},
        )
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["is_valid"] is True
    assert response.data["is_revoked"] is False
    assert response.data["snapshot"]["badge_name"] == "Verified Achievement"


def test_public_verification_identifies_revoked_credential(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(
        badge_award=award,
        is_revoked=True,
        revoked_at=timezone.now(),
        revoked_by=admin,
        revocation_reason="Issued in error.",
    )

    response = api_client.get(
        reverse(
            "public-credential-verification",
            kwargs={"public_id": credential.public_id},
        )
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["is_valid"] is False
    assert response.data["is_revoked"] is True


def test_public_verification_returns_404_for_unknown_identifier(api_client):
    response = api_client.get(
        reverse("public-credential-verification", kwargs={"public_id": uuid4()})
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


def make_certificate_background():
    buffer = BytesIO()
    Image.new("RGB", (1200, 800), "white").save(buffer, format="PNG")
    return SimpleUploadedFile(
        "background.png", buffer.getvalue(), content_type="image/png"
    )


def test_student_can_download_pdf_certificate_from_assigned_template(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    certificate_template = CertificateTemplate.objects.create(
        name="Downloadable Certificate",
        created_by=admin,
        background_image=make_certificate_background(),
        field_positions={
            "student_name": {"x": 50, "y": 48, "font_size": 32},
            "event_title": {"x": 50, "y": 65, "font_size": 20},
        },
    )
    event_badge.certificate_template = certificate_template
    event_badge.save(update_fields=["certificate_template"])
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(
        badge_award=award,
        snapshot={
            "student_name": "Certificate Student",
            "event_title": event.title,
            "badge_name": "Participation",
        },
    )
    api_client.force_authenticate(user=student)

    response = api_client.get(
        reverse("my-certificate-download", kwargs={"credential_id": credential.pk})
    )

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_student_cannot_download_another_students_certificate(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    certificate_template = CertificateTemplate.objects.create(
        name="Private Certificate",
        created_by=admin,
        background_image=make_certificate_background(),
    )
    event_badge.certificate_template = certificate_template
    event_badge.save(update_fields=["certificate_template"])
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=another_student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(badge_award=award)
    api_client.force_authenticate(user=student)

    response = api_client.get(
        reverse("my-certificate-download", kwargs={"credential_id": credential.pk})
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_revoked_credential_certificate_download_is_blocked(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    certificate_template = CertificateTemplate.objects.create(
        name="Revocation Test Certificate",
        created_by=admin,
        background_image=make_certificate_background(),
    )
    event_badge.certificate_template = certificate_template
    event_badge.save(update_fields=["certificate_template"])
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(badge_award=award, is_revoked=True)
    api_client.force_authenticate(user=student)

    response = api_client.get(
        reverse("my-certificate-download", kwargs={"credential_id": credential.pk})
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST



def test_downloaded_certificate_qr_points_to_public_verification(
    api_client, admin, student, event, monkeypatch
):
    event_badge = make_event_badge(event, admin)
    certificate_template = CertificateTemplate.objects.create(
        name="QR Certificate",
        created_by=admin,
        background_image=make_certificate_background(),
    )
    event_badge.certificate_template = certificate_template
    event_badge.save(update_fields=["certificate_template"])
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(badge_award=award)
    captured = {}
    original_add_data = __import__("qrcode").QRCode.add_data

    def capture_qr_data(qr_instance, data, *args, **kwargs):
        captured["data"] = data
        return original_add_data(qr_instance, data, *args, **kwargs)

    monkeypatch.setattr("badges.services.qrcode.QRCode.add_data", capture_qr_data)
    api_client.force_authenticate(user=student)

    response = api_client.get(
        reverse("my-certificate-download", kwargs={"credential_id": credential.pk})
    )

    verification_path = reverse(
        "public-credential-verification",
        kwargs={"public_id": credential.public_id},
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.content.startswith(b"%PDF")
    assert captured["data"].endswith(verification_path)
    assert str(credential.public_id) in captured["data"]



def test_admin_can_revoke_credential_and_public_verification_reflects_it(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(
        badge_award=award,
        snapshot={"student_name": "Test Student"},
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("credential-revoke", kwargs={"credential_id": credential.pk}),
        {"reason": "Credential was issued in error."},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    credential.refresh_from_db()
    assert credential.is_revoked is True
    assert credential.revoked_at is not None
    assert credential.revoked_by == admin
    assert credential.revocation_reason == "Credential was issued in error."
    assert response.data["is_revoked"] is True

    verification = api_client.get(
        reverse(
            "public-credential-verification",
            kwargs={"public_id": credential.public_id},
        )
    )
    assert verification.status_code == status.HTTP_200_OK
    assert verification.data["is_revoked"] is True
    assert verification.data["is_valid"] is False


def test_student_cannot_revoke_credential(api_client, student, admin, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(badge_award=award)
    api_client.force_authenticate(user=student)

    response = api_client.post(
        reverse("credential-revoke", kwargs={"credential_id": credential.pk}),
        {"reason": "Not authorized."},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    credential.refresh_from_db()
    assert credential.is_revoked is False


def test_unauthenticated_user_cannot_revoke_credential(
    api_client, student, admin, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(badge_award=award)

    response = api_client.post(
        reverse("credential-revoke", kwargs={"credential_id": credential.pk}),
        {"reason": "No authentication."},
        format="json",
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    credential.refresh_from_db()
    assert credential.is_revoked is False


def test_credential_revocation_requires_a_nonblank_reason(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(badge_award=award)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("credential-revoke", kwargs={"credential_id": credential.pk}),
        {"reason": "   "},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    credential.refresh_from_db()
    assert credential.is_revoked is False
    assert credential.revoked_at is None


def test_credential_cannot_be_revoked_twice(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    credential = Credential.objects.create(
        badge_award=award,
        is_revoked=True,
        revoked_at=timezone.now(),
        revoked_by=admin,
        revocation_reason="Original reason.",
    )
    original_revoked_at = credential.revoked_at
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        reverse("credential-revoke", kwargs={"credential_id": credential.pk}),
        {"reason": "Attempt to overwrite reason."},
        format="json",
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    credential.refresh_from_db()
    assert credential.revocation_reason == "Original reason."
    assert credential.revoked_at == original_revoked_at


def test_revoking_unknown_credential_returns_404(api_client, admin):
    from uuid import uuid4

    api_client.force_authenticate(user=admin)
    response = api_client.post(
        reverse("credential-revoke", kwargs={"credential_id": uuid4()}),
        {"reason": "Unknown credential."},
        format="json",
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


def bulk_credential_issue_url():
    return reverse("badge-award-bulk-issue-credentials")


def test_admin_can_bulk_issue_credentials_for_approved_awards(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    awards = [
        BadgeAward.objects.create(
            event_badge=event_badge,
            student=recipient,
            status=BadgeAward.Status.APPROVED,
        )
        for recipient in (student, another_student)
    ]
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_credential_issue_url(),
        {"award_ids": [str(award.pk) for award in awards]},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["requested_count"] == 2
    assert response.data["created_count"] == 2
    assert response.data["already_issued_count"] == 0
    assert Credential.objects.filter(badge_award__in=awards).count() == 2
    assert all(
        credential.issued_by == admin
        and credential.issuance_method == Credential.IssuanceMethod.AWARD
        for credential in Credential.objects.filter(badge_award__in=awards)
    )


def test_bulk_credential_issuance_is_idempotent(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    awards = [
        BadgeAward.objects.create(
            event_badge=event_badge,
            student=recipient,
            status=BadgeAward.Status.APPROVED,
        )
        for recipient in (student, another_student)
    ]
    existing = Credential.objects.create(badge_award=awards[0])
    api_client.force_authenticate(user=admin)
    payload = {"award_ids": [str(award.pk) for award in awards]}

    first = api_client.post(bulk_credential_issue_url(), payload, format="json")
    second = api_client.post(bulk_credential_issue_url(), payload, format="json")

    assert first.status_code == status.HTTP_200_OK
    assert first.data["created_count"] == 1
    assert first.data["already_issued_count"] == 1
    assert first.data["credentials"][0]["id"] == str(existing.pk)
    assert second.status_code == status.HTTP_200_OK
    assert second.data["created_count"] == 0
    assert second.data["already_issued_count"] == 2
    assert Credential.objects.filter(badge_award__in=awards).count() == 2


def test_bulk_credential_issuance_is_atomic_for_ineligible_award(
    api_client, admin, student, another_student, event
):
    event_badge = make_event_badge(event, admin)
    approved = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    pending = BadgeAward.objects.create(
        event_badge=event_badge,
        student=another_student,
        status=BadgeAward.Status.PENDING,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_credential_issue_url(),
        {"award_ids": [str(approved.pk), str(pending.pk)]},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert Credential.objects.count() == 0


def test_bulk_credential_issuance_rejects_unknown_award_id_without_changes(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        bulk_credential_issue_url(),
        {"award_ids": [str(award.pk), str(uuid4())]},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert Credential.objects.count() == 0


def test_bulk_credential_issuance_rejects_duplicate_and_empty_ids(
    api_client, admin, student, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=student,
        status=BadgeAward.Status.APPROVED,
    )
    api_client.force_authenticate(user=admin)

    duplicate = api_client.post(
        bulk_credential_issue_url(),
        {"award_ids": [str(award.pk), str(award.pk)]},
        format="json",
    )
    empty = api_client.post(
        bulk_credential_issue_url(),
        {"award_ids": []},
        format="json",
    )

    assert duplicate.status_code == status.HTTP_400_BAD_REQUEST
    assert empty.status_code == status.HTTP_400_BAD_REQUEST
    assert Credential.objects.count() == 0


def test_student_cannot_bulk_issue_credentials(
    api_client, student, another_student, admin, event
):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(
        event_badge=event_badge,
        student=another_student,
        status=BadgeAward.Status.APPROVED,
    )
    api_client.force_authenticate(user=student)

    response = api_client.post(
        bulk_credential_issue_url(),
        {"award_ids": [str(award.pk)]},
        format="json",
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert Credential.objects.count() == 0


def team_credential_issue_url(event, team, event_badge):
    return reverse(
        "team-credential-issue",
        kwargs={
            "event_slug": event.slug,
            "team_id": team.pk,
            "event_badge_id": event_badge.pk,
        },
    )


def make_approved_team(event, admin, members):
    team = Team.objects.create(
        event=event,
        name="Credential Test Team",
        leader=members[0],
        status=Team.Status.APPROVED,
        reviewed_by=admin,
        reviewed_at=timezone.now(),
    )
    memberships = []
    for index, student in enumerate(members):
        memberships.append(TeamMembership.objects.create(
            team=team,
            student=student,
            role=(
                TeamMembership.Role.LEADER
                if index == 0 else TeamMembership.Role.MEMBER
            ),
            status=TeamMembership.Status.ACCEPTED,
            invited_by=admin,
            responded_at=timezone.now(),
        ))
    return team, memberships


def test_admin_issues_individual_credentials_to_every_approved_team_member(
    api_client, admin, student, another_student, event, make_registration
):
    event_badge = make_event_badge(event, admin, name="Team Achievement")
    team, memberships = make_approved_team(
        event, admin, [student, another_student]
    )
    for member in (student, another_student):
        make_registration(member, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        team_credential_issue_url(event, team, event_badge),
        {"category": BadgeAward.Category.WINNER, "reason": "Won as a team."},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.data["recipient_count"] == 2
    assert response.data["created_count"] == 2
    assert response.data["already_issued_count"] == 0
    assert BadgeAward.objects.filter(event_badge=event_badge).count() == 2
    credentials = Credential.objects.filter(
        badge_award__event_badge=event_badge
    ).select_related("badge_award")
    assert credentials.count() == 2
    assert len({credential.public_id for credential in credentials}) == 2
    assert {credential.badge_award.student_id for credential in credentials} == {
        student.pk, another_student.pk
    }
    assert all(
        credential.issued_by == admin
        and credential.issuance_method == Credential.IssuanceMethod.MANUAL
        for credential in credentials
    )


def test_team_credential_issuance_is_idempotent(
    api_client, admin, student, another_student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    team, _ = make_approved_team(event, admin, [student, another_student])
    for member in (student, another_student):
        make_registration(member, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)
    url = team_credential_issue_url(event, team, event_badge)

    first = api_client.post(url, {}, format="json")
    second = api_client.post(url, {}, format="json")

    assert first.status_code == status.HTTP_200_OK
    assert first.data["created_count"] == 2
    assert second.status_code == status.HTTP_200_OK
    assert second.data["created_count"] == 0
    assert second.data["already_issued_count"] == 2
    assert BadgeAward.objects.filter(event_badge=event_badge).count() == 2
    assert Credential.objects.filter(
        badge_award__event_badge=event_badge
    ).count() == 2


def test_team_credential_issuance_requires_approved_team(
    api_client, admin, student, another_student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    team, _ = make_approved_team(event, admin, [student, another_student])
    team.status = Team.Status.PENDING
    team.save(update_fields=["status"])
    for member in (student, another_student):
        make_registration(member, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        team_credential_issue_url(event, team, event_badge), {}, format="json"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not BadgeAward.objects.exists()
    assert not Credential.objects.exists()


def test_team_credential_issuance_is_atomic_if_member_registration_is_not_approved(
    api_client, admin, student, another_student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    team, _ = make_approved_team(event, admin, [student, another_student])
    make_registration(student, status=Registration.Status.APPROVED)
    make_registration(another_student, status=Registration.Status.PENDING)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        team_credential_issue_url(event, team, event_badge), {}, format="json"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not BadgeAward.objects.exists()
    assert not Credential.objects.exists()


def test_team_credential_issuance_does_not_override_pending_member_award(
    api_client, admin, student, another_student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    team, _ = make_approved_team(event, admin, [student, another_student])
    for member in (student, another_student):
        make_registration(member, status=Registration.Status.APPROVED)
    BadgeAward.objects.create(
        event_badge=event_badge,
        student=another_student,
        status=BadgeAward.Status.PENDING,
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        team_credential_issue_url(event, team, event_badge), {}, format="json"
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not Credential.objects.exists()
    assert BadgeAward.objects.filter(
        event_badge=event_badge, status=BadgeAward.Status.PENDING
    ).count() == 1


def test_team_credential_issuance_rejects_badge_from_another_event(
    api_client, admin, student, another_student, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    other_event = Event.objects.create(
        title="Other Credential Event",
        description=event.description,
        venue=event.venue,
        starts_at=event.starts_at,
        ends_at=event.ends_at,
        registration_opens_at=event.registration_opens_at,
        registration_closes_at=event.registration_closes_at,
        capacity=10,
        status=Event.Status.PUBLISHED,
        created_by=admin,
    )
    other_badge = make_event_badge(other_event, admin, name="Other Event Badge")
    team, _ = make_approved_team(event, admin, [student, another_student])
    for member in (student, another_student):
        make_registration(member, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        team_credential_issue_url(event, team, other_badge), {}, format="json"
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert not BadgeAward.objects.exists()
    assert not Credential.objects.exists()


def test_student_cannot_issue_team_credentials(
    api_client, student, another_student, admin, event, make_registration
):
    event_badge = make_event_badge(event, admin)
    team, _ = make_approved_team(event, admin, [student, another_student])
    for member in (student, another_student):
        make_registration(member, status=Registration.Status.APPROVED)
    api_client.force_authenticate(user=student)

    response = api_client.post(
        team_credential_issue_url(event, team, event_badge), {}, format="json"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert not BadgeAward.objects.exists()
    assert not Credential.objects.exists()



def credential_replace_url(credential):
    return reverse("credential-replace", kwargs={"credential_id": credential.pk})


def test_admin_can_replace_credential_and_preserves_original_verification(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student, status=BadgeAward.Status.APPROVED, category=BadgeAward.Category.WINNER)
    original = Credential.objects.create(badge_award=award, snapshot={"student_name": "Old Student Name"})
    api_client.force_authenticate(user=admin)

    response = api_client.post(credential_replace_url(original), {"reason": "Corrected the recipient name."}, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    original.refresh_from_db()
    replacement = Credential.objects.get(replaces=original)
    assert original.is_revoked is True
    assert original.revoked_by == admin
    assert original.revocation_reason == "Replaced: Corrected the recipient name."
    assert replacement.public_id != original.public_id
    assert replacement.badge_award == award
    assert replacement.issued_by == admin
    assert replacement.issuance_method == Credential.IssuanceMethod.REISSUE
    assert replacement.replacement_reason == "Corrected the recipient name."
    assert response.data["original"]["public_id"] == str(original.public_id)
    assert response.data["replacement"]["public_id"] == str(replacement.public_id)

    old_verification = api_client.get(reverse("public-credential-verification", kwargs={"public_id": original.public_id}))
    new_verification = api_client.get(reverse("public-credential-verification", kwargs={"public_id": replacement.public_id}))
    assert old_verification.status_code == status.HTTP_200_OK
    assert old_verification.data["is_valid"] is False
    assert old_verification.data["replacement_public_id"] == str(replacement.public_id)
    assert new_verification.status_code == status.HTTP_200_OK
    assert new_verification.data["is_valid"] is True
    assert new_verification.data["replaces_public_id"] == str(original.public_id)


def test_credential_cannot_be_replaced_twice(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student, status=BadgeAward.Status.APPROVED)
    original = Credential.objects.create(badge_award=award)
    original.is_revoked = True
    original.revoked_at = timezone.now()
    original.revoked_by = admin
    original.revocation_reason = "Previously replaced."
    original.save(update_fields=["is_revoked", "revoked_at", "revoked_by", "revocation_reason"])
    Credential.objects.create(badge_award=award, replaces=original, issuance_method=Credential.IssuanceMethod.REISSUE, replacement_reason="First replacement.")
    api_client.force_authenticate(user=admin)

    response = api_client.post(credential_replace_url(original), {"reason": "Second replacement attempt."}, format="json")

    assert response.status_code == status.HTTP_409_CONFLICT
    assert Credential.objects.filter(badge_award=award).count() == 2


def test_student_cannot_replace_credential(api_client, student, admin, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student, status=BadgeAward.Status.APPROVED)
    credential = Credential.objects.create(badge_award=award)
    api_client.force_authenticate(user=student)

    response = api_client.post(credential_replace_url(credential), {"reason": "Unauthorized replacement."}, format="json")

    assert response.status_code == status.HTTP_403_FORBIDDEN
    credential.refresh_from_db()
    assert credential.is_revoked is False
    assert Credential.objects.filter(badge_award=award).count() == 1


def test_credential_replacement_requires_nonblank_reason(api_client, admin, student, event):
    event_badge = make_event_badge(event, admin)
    award = BadgeAward.objects.create(event_badge=event_badge, student=student, status=BadgeAward.Status.APPROVED)
    credential = Credential.objects.create(badge_award=award)
    api_client.force_authenticate(user=admin)

    response = api_client.post(credential_replace_url(credential), {"reason": "   "}, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    credential.refresh_from_db()
    assert credential.is_revoked is False
    assert Credential.objects.filter(badge_award=award).count() == 1


def test_unknown_credential_cannot_be_replaced(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(reverse("credential-replace", kwargs={"credential_id": uuid4()}), {"reason": "Unknown credential."}, format="json")
    assert response.status_code == status.HTTP_404_NOT_FOUND
