from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.core.management import call_command
from django.utils import timezone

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
