# Deployment

Use the [Compose runbook](../deploy/local/README.md) for configuration, empty-database initialization, startup, and read-only smoke checks.

For Vercel frontend hosting with a separately hosted FastAPI service, follow the [Vercel hosting plan](VERCEL_HOSTING_PLAN.md). It separates preparation from database-dependent release acceptance.

The [Vercel deployment runbook](VERCEL_DEPLOYMENT.md) covers the implemented settings, protected Preview mode, checks and promotion. The [persistent backend runbook](../deploy/hosted/README.md) covers API startup, media storage and supervised workers.

The deployment consists of PostgreSQL, FastAPI, the Next.js standalone frontend, and Nginx. The default public binding is loopback. Named volumes hold database data and uploaded media. Provider credentials, SMTP settings, encryption keys, and JWT secrets belong in private configuration.

Before a production release, verify live database locking, checkout/retry behavior, inventory allocation, ownership and permissions, media durability, actual email/provider behavior, TLS and cookie security, monitoring, and restoration of database and media backups. Run full browser journeys through the gateway. See [testing](TESTING.md) and the [remaining work](ROADMAP.md).

## Rollback

Preserve a previously tested application image or source revision and a verified backup before deployment. Roll back application images through the reviewed deployment process. Check migration compatibility before selecting an older application version. Do not downgrade a schema or delete named volumes as an automatic response to an interface failure.

The retired PHP/static-front-end rollback package is held in the separate local history archive. It is not shipped or required by the current Compose stack. Restore historical tooling only into a separate directory for a deliberate compatibility review.
