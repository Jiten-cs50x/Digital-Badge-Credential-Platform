from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from notifications.models import OutboundEmail


class Command(BaseCommand):
    help = "Requeue permanently failed emails after the delivery issue is resolved."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1 or limit > 1000:
            raise CommandError("--limit must be between 1 and 1000.")

        email_ids = list(
            OutboundEmail.objects.filter(status=OutboundEmail.Status.FAILED)
            .order_by("updated_at")
            .values_list("pk", flat=True)[:limit]
        )
        updated = OutboundEmail.objects.filter(
            pk__in=email_ids, status=OutboundEmail.Status.FAILED
        ).update(
            status=OutboundEmail.Status.PENDING,
            attempts=0,
            next_attempt_at=timezone.now(),
            last_error="",
            sent_at=None,
        )
        self.stdout.write(
            self.style.SUCCESS(f"Requeued {updated} failed email(s).")
        )
