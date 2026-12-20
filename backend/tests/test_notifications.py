from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from django.urls import reverse
from rest_framework.test import APIClient

from registrations.models import Registration, Team, TeamMembership

from notifications.models import OutboundEmail
from notifications.services import enqueue_email


pytestmark = pytest.mark.django_db


def test_enqueue_email_persists_without_sending_immediately():
    queued = enqueue_email(
        "student@example.com",
        "Registration received",
        "Your registration is pending.",
        dedupe_key="registration:1:pending",
    )

    assert queued.status == OutboundEmail.Status.PENDING
    assert queued.attempts == 0
    assert len(mail.outbox) == 0


def test_enqueue_email_deduplicates_by_key():
    first = enqueue_email(
        "student@example.com", "Subject", "Message", dedupe_key="unique:event:1"
    )
    second = enqueue_email(
        "student@example.com", "Different subject", "Different message",
        dedupe_key="unique:event:1",
    )

    assert first.pk == second.pk
    assert OutboundEmail.objects.count() == 1


def test_worker_sends_queued_email_and_marks_it_sent():
    queued = enqueue_email("student@example.com", "Hello", "Welcome")

    call_command("process_outbound_emails")

    queued.refresh_from_db()
    assert queued.status == OutboundEmail.Status.SENT
    assert queued.attempts == 1
    assert queued.sent_at is not None
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["student@example.com"]


def test_worker_retries_failed_email_with_backoff():
    queued = enqueue_email("student@example.com", "Hello", "Welcome")
    with patch(
        "notifications.management.commands.process_outbound_emails.send_mail",
        side_effect=OSError("SMTP temporarily unavailable"),
    ):
        call_command("process_outbound_emails", max_attempts=3)

    queued.refresh_from_db()
    assert queued.status == OutboundEmail.Status.PENDING
    assert queued.attempts == 1
    assert "SMTP temporarily unavailable" in queued.last_error
    assert queued.next_attempt_at > timezone.now()


def test_worker_marks_email_failed_after_final_attempt():
    queued = enqueue_email("student@example.com", "Hello", "Welcome")
    queued.attempts = 2
    queued.save(update_fields=["attempts"])

    with patch(
        "notifications.management.commands.process_outbound_emails.send_mail",
        side_effect=OSError("SMTP unavailable"),
    ):
        call_command("process_outbound_emails", max_attempts=3)

    queued.refresh_from_db()
    assert queued.status == OutboundEmail.Status.FAILED
    assert queued.attempts == 3


def test_worker_does_not_process_email_before_retry_time():
    queued = enqueue_email("student@example.com", "Hello", "Welcome")
    queued.next_attempt_at = timezone.now() + timedelta(hours=1)
    queued.save(update_fields=["next_attempt_at"])

    call_command("process_outbound_emails")

    queued.refresh_from_db()
    assert queued.status == OutboundEmail.Status.PENDING
    assert queued.attempts == 0
    assert len(mail.outbox) == 0



def test_student_registration_queues_confirmation_email(api_client, student, event):
    api_client.force_authenticate(student)

    response = api_client.post(
        reverse("event-register", kwargs={"slug": event.slug}),
        {"answers": {}},
        format="json",
    )

    assert response.status_code == 201
    queued = OutboundEmail.objects.get(recipient=student.email)
    assert event.title in queued.subject
    assert queued.status == OutboundEmail.Status.PENDING


def test_registration_review_queues_status_email(
    api_client, admin, student, event, make_registration
):
    registration = make_registration(student, Registration.Status.PENDING)
    api_client.force_authenticate(admin)

    response = api_client.post(
        reverse("registration-review", kwargs={"pk": registration.pk}),
        {"status": Registration.Status.REJECTED, "review_notes": "Incomplete details."},
        format="json",
    )

    assert response.status_code == 200
    queued = OutboundEmail.objects.get(recipient=student.email)
    assert "Registration update" in queued.subject
    assert "Rejected" in queued.message


def test_team_invitation_queues_email_for_invited_student(
    api_client, student, another_student, event
):
    event.team_registration_enabled = True
    event.min_team_size = 2
    event.max_team_size = 5
    event.save(update_fields=[
        "team_registration_enabled", "min_team_size", "max_team_size"
    ])
    team = Team.objects.create(event=event, name="Notification Team", leader=student)
    TeamMembership.objects.create(
        team=team,
        student=student,
        role=TeamMembership.Role.LEADER,
        status=TeamMembership.Status.ACCEPTED,
        invited_by=student,
        responded_at=timezone.now(),
    )
    api_client.force_authenticate(student)

    response = api_client.post(
        reverse("team-invite", kwargs={"pk": team.pk}),
        {"email": another_student.email},
        format="json",
    )

    assert response.status_code == 201
    queued = OutboundEmail.objects.get(recipient=another_student.email)
    assert "Team invitation" in queued.subject
    assert team.name in queued.message


def test_failed_email_can_be_manually_requeued():
    queued = enqueue_email("student@example.com", "Hello", "Welcome")
    queued.status = OutboundEmail.Status.FAILED
    queued.attempts = 5
    queued.last_error = "SMTP unavailable"
    queued.save(update_fields=["status", "attempts", "last_error"])

    call_command("retry_failed_emails")

    queued.refresh_from_db()
    assert queued.status == OutboundEmail.Status.PENDING
    assert queued.attempts == 0
    assert queued.last_error == ""
    assert queued.next_attempt_at <= timezone.now()
