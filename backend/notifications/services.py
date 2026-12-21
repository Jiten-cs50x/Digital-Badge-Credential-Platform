from django.db import IntegrityError, transaction

from .models import OutboundEmail


def enqueue_email(recipient, subject, message, dedupe_key=None):
    """Persist an email for asynchronous delivery; never contact SMTP in a request."""
    recipient = str(recipient or "").strip()
    if not recipient:
        return None

    if dedupe_key:
        existing = OutboundEmail.objects.filter(dedupe_key=dedupe_key).first()
        if existing:
            return existing

    try:
        with transaction.atomic():
            return OutboundEmail.objects.create(
                recipient=recipient,
                subject=subject,
                message=message,
                dedupe_key=dedupe_key or None,
            )
    except IntegrityError:
        if dedupe_key:
            return OutboundEmail.objects.get(dedupe_key=dedupe_key)
        raise
