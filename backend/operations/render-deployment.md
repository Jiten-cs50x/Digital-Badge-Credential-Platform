# Render deployment preparation

This repository includes a Render Blueprint at the repository root. It defines the Django web service only; it does not deploy automatically until the Blueprint is imported and confirmed in Render.

## Before creating the service

1. Push/merge the intended backend branch into the deployment branch only when the team is ready. Do not deploy an unfinished branch accidentally.
2. Create the Render Web Service from this repository and select the branch to deploy.
3. Review `render.yaml`. It sets `rootDir: backend`, installs requirements, runs `collectstatic`, and starts Gunicorn.
4. Set the following values in Render's environment dashboard:
   - `DATABASE_URL`: Neon pooled PostgreSQL connection string (SSL enabled).
   - `ALLOWED_HOSTS`: the Render service hostname, e.g. `digital-badge-api.onrender.com`.
   - `FRONTEND_URL`: the final HTTPS frontend origin.
   - `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS`: the exact HTTPS frontend origin(s), comma-separated.
   - Google OAuth client ID, R2 credentials/endpoint/public hostname, and SMTP credentials.
5. Keep `DEBUG=False`, `USE_X_FORWARDED_PROTO=True`, `SECURE_SSL_REDIRECT=True`, and `USE_OBJECT_STORAGE=True` in production.
6. Never commit production secrets or paste them into source control.

## Database migrations

The Blueprint deliberately does not run migrations in the build command. Builds should not mutate the production database. After the first service deploy, open the Render service Shell and run:

```bash
python manage.py migrate
python manage.py check --deploy
```

For later releases, review migrations and take a database backup before applying them. Run `python manage.py migrate` as a controlled release step before routing traffic to code that requires the new schema.

## Outbound email worker

The API persists outgoing email in PostgreSQL; it does not send queued mail during requests. Create a separate Render Cron Job using the same repository and branch, root directory `backend`, and the same environment variables as the web service. Set its command to:

```bash
python manage.py process_outbound_emails --batch-size 50
```

Schedule it every minute. The cron job is a separate billable Render service; check current pricing before creating it. Do not run multiple overlapping cron jobs unless the queue worker's concurrency behavior has been reviewed.

## Deployment verification

After configuration and migration:

- Confirm the API responds over HTTPS.
- Open `/admin/` and verify static CSS/JavaScript load.
- Open `/api/v1/schema/` and `/api/v1/docs/`.
- Verify CORS from the deployed frontend origin.
- Verify R2 public assets load and private payment receipts remain inaccessible without Accounts authorization.
- Test email delivery and confirm queued messages become SENT.
- Confirm Neon backups and the separate offsite backup procedure are active.

This file is a preparation checklist, not confirmation that a live Render service has been created or deployed.
