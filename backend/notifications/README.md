# Outbound email delivery

The API stores outgoing messages in the `notifications.OutboundEmail` table.
Requests do not wait for email delivery. A separate worker delivers queued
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
errors in Django admin under Outbound emails. After correcting the email
provider issue, requeue failed messages with
`python manage.py retry_failed_emails` (optionally `--limit 250`).

## Resend HTTPS backend

For Render Free, use the Resend API backend rather than SMTP because Render
blocks outbound SMTP ports 465 and 587 on free web services.

Configure:

- `EMAIL_BACKEND=notifications.email_backend.ResendEmailBackend`
- `RESEND_API_KEY`: API key stored as a deployment secret.
- `DEFAULT_FROM_EMAIL`: sender address verified with Resend.

The backend sends messages over HTTPS to Resend's email API. It supports the
plain-text notification messages currently produced by this application and
HTML alternatives. The queue's existing retry policy handles provider/API
failures. Do not log or expose the API key.

## External scheduling

The protected endpoint
`POST /api/v1/internal/process-outbound-emails/` runs a batch of up to 50
queued messages. It requires the `X-Job-Token` request header to match the
secret `OUTBOUND_EMAIL_JOB_TOKEN` environment variable. Requests without a
valid token are rejected. Keep the token out of source control and frontend
code.

For the Render Free deployment, cron-job.org can call this endpoint every 10
minutes. That interval also prevents Render's 15-minute idle timeout, keeping
the API warm. This uses nearly all of one Render Free service's monthly
instance-hour allowance, so account for the shared 750-hour workspace quota.
If the scheduler stops running long enough for the service to sleep, its next
request may take about a minute to complete while Render starts the service.

The command-line worker remains available for local use and controlled manual
processing. Do not run overlapping scheduler jobs unless queue concurrency has
been reviewed.

Delivery is at-least-once: if the email provider accepts a message but the
worker loses its database connection before recording success, a retry can
send a duplicate. Keep notification deduplication keys stable and message
content safe to receive more than once.
