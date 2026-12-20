# Outbound email delivery

The API stores outgoing messages in the `notifications.OutboundEmail` table.
Requests do not wait for SMTP delivery. A separate worker process delivers queued
messages using Django's configured email backend.

## Run locally

After applying migrations:

```powershell
python manage.py process_outbound_emails
```

The worker processes up to 50 due messages. Options:

```powershell
python manage.py process_outbound_emails --batch-size 100 --max-attempts 5
```

Failed attempts are retried with exponential backoff (starting at one minute,
capped at one hour). Messages become permanently failed after the configured
maximum number of attempts. Administrators can inspect queue state and delivery
errors in Django admin under Outbound emails. After correcting the SMTP issue,
requeue failed messages with `python manage.py retry_failed_emails` (optionally
`--limit 250`).

## Deployment

Run `process_outbound_emails` on a schedule (for example, every minute) using
the hosting provider's cron/scheduler or a continuously running worker process.
Use the same PostgreSQL database and SMTP environment variables as the API.
Do not expose the queue as a public API. Restrict Django admin access and protect
SMTP credentials as deployment secrets.

This database-backed queue avoids a separate broker service and is suitable for
the project's initial low-cost deployment. Delivery is at-least-once: if an SMTP
server accepts a message but the worker loses its database connection before
recording success, a retry can send a duplicate. Keep notification deduplication
keys stable and make message content safe to receive more than once.
