# Persistent backend host

These definitions run FastAPI, the email worker and maintenance jobs on a Linux host
with Docker Compose and persistent disk. PostgreSQL provisioning, migrations and
external provider installation are separate prerequisites.

## Configure and start

Build and publish an immutable image from the repository root:

```sh
docker build -f deploy/local/Dockerfile.api -t YOUR_REGISTRY/smartstock-api:REVIEWED_COMMIT .
docker push YOUR_REGISTRY/smartstock-api:REVIEWED_COMMIT
```

Install the deployment files at `/opt/smartstock/deploy/hosted`. Copy `.env.example`
to `.env`, supply real values, and restrict the file to its owner. Keep signing and
outbox encryption keys stable across releases. The example deliberately fails the
production safety policy until its placeholders are replaced.

Configure the host's HTTPS ingress to proxy to `127.0.0.1:8000`. Set
`FORWARDED_ALLOW_IPS` to the actual ingress IP addresses or bounded networks as seen
inside the container. Empty disables forwarded-header trust; wildcards and
Internet-wide networks are rejected. The API's plain HTTP port stays loopback-bound.
Restrict the host firewall to HTTPS and necessary administrative access.

Review configuration without publishing the resolved secret-bearing model:

```sh
cd /opt/smartstock/deploy/hosted
docker compose config --quiet
docker compose run --rm --no-deps api python -m app.hosting_preflight \
  --frontend-origin https://YOUR_FRONTEND.vercel.app --database-deferred
```

Preflight reads configuration and makes no network requests. It checks exact CORS
origins, all four email URLs and the current production policy. It never certifies
a working database, SMTP delivery, a persistent mount or a ready shop. Remove
`--database-deferred` when checking the real database connection.

After the deferred database, existing migrations and SMTP acceptance are complete:

```sh
docker compose up -d api email-outbox
docker compose ps
```

`/api/v1/health/live` checks the process. `/api/v1/health/ready` checks the database
and must pass before accepting traffic. The container health check uses liveness;
the ingress and release gate must check readiness separately. Do not start workers
against an unprepared database.

The image runs as UID/GID 10001. API and maintenance jobs share the named media volume
at `/data/media`. A managed host needs an equivalent persistent mount with matching
permissions. Back it up, test restoration and alert on capacity before allowing uploads.

## Workers and maintenance

The email service restarts on failure and has a 45-second shutdown grace period.
Verify outbox delivery, retries, lease recovery and dead messages with real SMTP.
Logs rotate at three 10 MiB files. Connect API failures, failed jobs, disk capacity
and outbox backlog to the selected host's monitoring.

The `systemd/` examples assume Docker at `/usr/bin/docker` and the exact installation
path above. Validate them with `systemd-analyze verify` on that host, then install
and enable the two timer/service pairs after database acceptance. The reservation
job examines at most 100 orders, times out after 50 seconds and runs one minute after
its previous completion. The media audit runs daily in dry-run mode and times out
after ten minutes. It never deletes files.

Each timer targets one oneshot service, preventing overlapping runs. Fixed one-off
container names also prevent duplicate named jobs. `ExecStopPost` removes only that
job container after completion or timeout and preserves the shared volume. Use one
scheduler, and route failed unit states/container exits to alerts.

Manual equivalents, with the corresponding scheduler stopped, are:

```sh
docker compose --profile maintenance run --rm --no-deps reservation-expiry
docker compose --profile maintenance run --rm --no-deps media-audit
```

Review dry-run findings and backups before issuing any separate deletion command.
The templates never pass `--apply` to media cleanup.

## Acceptance and recovery

Verify all email flows, secure refresh cookies through Vercel, Origin enforcement,
anonymous-access rejection, the 5 MiB upload boundary, reservation expiry, worker
retries and AI quotas using real staging services. Record the frontend deployment,
backend image digest and migration revision. Roll back to a tested compatible pair.
Frontend rollback does not reverse orders, migrations or delivered email.

These templates have no live-host, volume, SMTP or PostgreSQL acceptance attached.
