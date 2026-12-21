from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from notifications.models import OutboundEmail


class Command(BaseCommand):
    help = "Deliver queued emails and schedule bounded retries for transient failures."

    def add_arguments(self, parser):
        parser.add_argument("--batch-size", type=int, default=50)
        parser.add_argument("--max-attempts", type=int, default=None)

    def handle(self, *args, **options):
        if not settings.EMAIL_DELIVERY_ENABLED:
            self.stdout.write(
                "Email delivery is disabled; queued emails remain pending."
            )
            return

        batch_size = options["batch_size"]
        max_attempts = options["max_attempts"]
        if batch_size < 1 or batch_size > 500:
            raise CommandError("--batch-size must be between 1 and 500.")
        if max_attempts is not None and (max_attempts < 1 or max_attempts > 20):
            raise CommandError("--max-attempts must be between 1 and 20.")

        now = timezone.now()
        email_ids = list(
            OutboundEmail.objects.filter(
                status=OutboundEmail.Status.PENDING,
                next_attempt_at__lte=now,
            ).order_by("created_at").values_list("pk", flat=True)[:batch_size]
        )
        sent = failed = deferred = 0

        for email_id in email_ids:
            # Keep the row lock until the SMTP attempt and state update complete.
            # A concurrent worker will re-check status after acquiring this lock.
            with transaction.atomic():
                email = (
                    OutboundEmail.objects.select_for_update()
                    .filter(pk=email_id)
                    .first()
                )
                if (
                    email is None
                    or email.status != OutboundEmail.Status.PENDING
                    or email.next_attempt_at > timezone.now()
                ):
                    deferred += 1
                    continue

                email.attempts += 1
                email.last_attempt_at = timezone.now()
                if max_attempts is not None:
                    email.max_attempts = max_attempts
                try:
                    delivered = send_mail(
                        subject=email.subject,
                        message=email.message,
                        from_email=None,
                        recipient_list=[email.recipient],
                        fail_silently=False,
                    )
                    if delivered != 1:
                        raise RuntimeError("The email backend did not confirm delivery.")
                except Exception as exc:
                    email.last_error = f"{type(exc).__name__}: {exc}"[:4000]
                    if email.attempts >= email.max_attempts:
                        email.status = OutboundEmail.Status.FAILED
                        failed += 1
                    else:
                        delay_seconds = min(60 * (2 ** (email.attempts - 1)), 3600)
                        email.next_attempt_at = timezone.now() + timedelta(
                            seconds=delay_seconds
                        )
                        deferred += 1
                else:
                    email.status = OutboundEmail.Status.SENT
                    email.sent_at = timezone.now()
                    email.last_error = ""
                    sent += 1

                email.save(update_fields=[
                    "attempts", "max_attempts", "last_attempt_at", "last_error",
                    "status", "next_attempt_at", "sent_at", "updated_at",
                ])

        self.stdout.write(
            self.style.SUCCESS(
                f"Email processing complete: {sent} sent, {failed} permanently failed, "
                f"{deferred} deferred."
            )
        )
