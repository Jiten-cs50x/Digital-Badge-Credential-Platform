# Database backup and restore operations

This runbook applies to the PostgreSQL database used by the Digital Badge
Credential Platform, including a Neon-hosted production database.

## 1. Backup policy

Neon's built-in restore/PITR features are useful for short-term recovery, but
their retention and availability depend on the selected plan. Maintain an
independent backup outside the Neon project.

Recommended initial policy:

- Take a database backup daily once real production data exists.
- Keep at least 7 daily backups and 4 weekly backups.
- Store backups outside the application repository and, ideally, outside the
  Neon project/account.
- Encrypt backups at rest and restrict access to the small set of operators
  who need recovery access.
- Never commit database dumps, credentials, or .env files to Git.
- Periodically perform a restore into a separate, non-production database and
  verify that the application can read the restored data.

For a small initial deployment, a scheduled host task or a trusted backup
machine running PostgreSQL client tools is sufficient. Automate it only after
the production host and secure backup destination have been selected.

## 2. Create a database backup

Install PostgreSQL command-line client tools compatible with the server version.
Use the **direct (unpooled) Neon connection string** for database maintenance
and backup operations. Do not use the pooled -pooler endpoint for pg_dump.

In PowerShell, set the direct connection string as a temporary environment
variable. Obtain it from the Neon dashboard; do not paste it into source code
or commit it:

~~~powershell
$env:DATABASE_URL_UNPOOLED = "postgresql://USER:PASSWORD@DIRECT_HOST/DBNAME?sslmode=require"
~~~

Create a custom-format dump:

~~~powershell
$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
pg_dump --format=custom --no-owner --no-acl --file="digital-badge-$timestamp.dump" "$env:DATABASE_URL_UNPOOLED"
~~~

Check that the command completed successfully and that the output file exists
and has a plausible non-zero size. Protect the file as sensitive data: it may
contain personal information, registration records, and payment evidence
metadata.

After the backup has been safely transferred to its protected destination,
remove the temporary environment variable:

~~~powershell
Remove-Item Env:DATABASE_URL_UNPOOLED
~~~

## 3. Restore into a separate database

Prefer restoring into a new Neon branch or a separate empty database first.
This avoids overwriting production while validating a backup.

Set the direct connection string for the **restore target**:

~~~powershell
$env:DATABASE_URL_UNPOOLED = "postgresql://USER:PASSWORD@RESTORE_HOST/RESTORE_DB?sslmode=require"
~~~

Restore the custom-format dump:

~~~powershell
pg_restore --no-owner --no-acl --dbname="$env:DATABASE_URL_UNPOOLED" ".\digital-badge-YYYYMMDD-HHMMSS.dump"
~~~

Then point a local/staging backend configuration at the restored database and
run:

~~~powershell
python manage.py check
python manage.py showmigrations
pytest -v
~~~

The full test suite uses a test database; it does not by itself prove that the
restored production data is correct. Also perform application-level checks:
confirm that expected users, events, registrations, credentials, and payment
records exist, and verify that credential verification still works.

### Restoring over an existing database

A restore that uses pg_restore --clean --if-exists can drop and recreate
database objects. It is destructive. Do not run it against production unless
the recovery decision is approved, a recent backup of the current state has
been secured, and the target connection has been independently verified.
Prefer a new branch/database followed by a controlled cutover.

## 4. Uploaded files need a separate backup

A PostgreSQL dump does **not** include files stored on the application
filesystem. The platform has uploaded content such as payment receipt evidence
and certificate background images. Before production launch:

- Identify the configured storage location for public and private uploads.
- Use durable persistent storage or an object-storage service rather than an
  ephemeral application container filesystem.
- Back up private receipt files with access controls and encryption.
- Back up certificate/template assets as well.
- Keep file backups coordinated with database backups so restored database
  records do not point to missing files.
- Test restoring both the database and a sample of uploaded files.

Do not copy private uploads into a public static/media directory or expose
receipt paths through public URLs.

## 5. Recovery checklist

1. Identify the incident and choose a recovery point.
2. Stop or restrict writes if necessary to avoid new data diverging during
   recovery.
3. Preserve the current database state where possible.
4. Restore the selected dump into a new database/branch.
5. Restore the corresponding uploaded-file backup.
6. Validate migrations, application startup, representative records, and
   public credential verification.
7. Update the application's database/storage secrets only after validation.
8. Re-enable traffic and monitor errors, email delivery, and database health.
9. Record the recovery point, actions taken, and any data loss window.

## 6. Secrets and operational cautions

- Keep direct and pooled Neon connection strings in deployment secrets.
- Use the pooled connection string for normal web application traffic where
  appropriate; use the direct connection for maintenance operations.
- Never print connection strings in logs or share them in issue trackers.
- Restrict backup destination permissions and test that backups are readable.
- A successful pg_dump is not proof of recoverability; a restore test is
  required.
