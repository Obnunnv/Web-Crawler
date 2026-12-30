# Deployment and recovery

## Local operation

Python 3.12+ with SQLite FTS5 can run the application directly. Create the first account with `init-admin`, then run `serve`. The default bind is loopback. Multiple operators can sign in through the same browser address.

For containers, use `docker compose build`, `docker compose run --rm app init-admin admin`, and `docker compose up -d`. The local Compose file publishes only on 127.0.0.1. Set `BASSOON_LOCAL_PORT` to change the host port.

## Remote HTTPS

Set `BASSOON_DOMAIN` to a DNS name pointing to the host. Open TCP 80 and 443 to Caddy. Run

```bash
docker compose -f compose.remote.yml build
docker compose -f compose.remote.yml run --rm app init-admin admin
docker compose -f compose.remote.yml up -d
docker compose -f compose.remote.yml logs -f
```

Caddy obtains and renews certificates for the configured domain. Its data and configuration volumes must persist. The application has no published port. The backend network uses 172.30.89.0/24 and trusts the proxy at 172.30.89.2. If this subnet conflicts with your network, change the Compose subnet, proxy address and trusted proxy setting together.

For a private server with an existing TLS proxy, configure `BASSOON_HOST`, `BASSOON_PORT` and `BASSOON_PUBLIC_ORIGIN=https://your-host`. Preserve the original Host header. Configure the exact proxy address in `BASSOON_TRUSTED_PROXIES` and overwrite X-Real-IP. Restrict direct access to the app port. Internal PKI is supported through your proxy.

The core container includes no browser or PDF extras. Build a separately controlled image and isolated browser environment before enabling those integrations. The remote Compose example leaves private crawling and browser rendering disabled.

## Upgrading a v1 database

Stop every old application process and make a consistent backup. The new application migrates the database on opening it. Initialize an administrator with `init-admin admin --adopt-legacy` to assign all unowned crawls to that account. Alternatively, initialize without adoption and use the administration screen later.

Adoption is explicit and assigns all unowned crawls to one account. Existing crawl snapshots and frontier state remain intact. Interrupted jobs are paused on service startup.

## Backups and rollback

Use SQLite's backup API for a consistent live backup. For example, with Compose

```bash
docker compose exec -T app python -c "import sqlite3; s=sqlite3.connect('/data/bassoon.sqlite'); d=sqlite3.connect('/data/backup.sqlite'); s.backup(d); d.close(); s.close()"
docker compose cp app:/data/backup.sqlite ./backup.sqlite
```

Use the matching `-f compose.remote.yml` option for remote deployments. Store backups securely off the application volume. Stop the service before restoring a backup. Rollback to v1 requires restoring the pre-migration backup with the old application image. Preserve the current database before rollback.

## Operations

Health checks use `/healthz`. Administrators can inspect active jobs, request counts, resource limits and audit events in the dashboard. Application logs go to stdout. Set log retention and volume quotas on the host. Avoid running multiple app replicas against the same SQLite volume.
