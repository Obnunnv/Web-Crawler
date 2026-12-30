# Bassoon Crawler

A local-first, multi-operator web crawler. Operators can manage independent crawls, share selected jobs, search extracted content, and inspect progress through an authenticated browser interface.

The core runtime uses Python 3.12+ and SQLite with FTS5. It needs no cloud services or third-party Python packages.

## Local Python deployment

From the repository root, create the first administrator and start the dashboard.

```bash
PYTHONPATH=src python3 -m bassoon --db bassoon.sqlite init-admin admin
PYTHONPATH=src python3 -m bassoon --db bassoon.sqlite serve
```

Open http://127.0.0.1:8080. Sign in and create additional accounts under Administration. Passwords must contain at least 12 characters. There is no default password.

For an existing v1 database, back it up and stop the old application first. Add `--adopt-legacy` to the init-admin command to assign all previous crawls to the new administrator, or adopt them later through Administration. Unassigned legacy data is inaccessible to operators.

## Local Docker Compose

```bash
docker compose build
docker compose run --rm app init-admin admin
docker compose up -d
```

Open http://127.0.0.1:8080. The named volume retains data across restarts. Set `BASSOON_LOCAL_PORT` in `.env` to change the host port. Copy `.env.example` for examples.

## Remote deployment

Configure a DNS name pointing to your server and allow inbound TCP ports 80 and 443 to the proxy. Set `BASSOON_DOMAIN` in `.env` or the shell, then run

```bash
docker compose -f compose.remote.yml build
docker compose -f compose.remote.yml run --rm app init-admin admin
docker compose -f compose.remote.yml up -d
```

Open `https://YOUR_DOMAIN`. Caddy terminates HTTPS and stores certificates in named volumes. The application port is private to the container networks. See [deployment](docs/deployment.md) for private TLS, backups, and configuration.

## Features

- Durable asynchronous crawling with depth, page, discovery and rate limits
- Robots rules, sitemaps, URL deduplication, redirects and retries
- HTML, XML, RSS, Atom, optional PDF extraction and optional isolated browser rendering
- SQLite FTS5 search, content fingerprints and incremental revisits
- JSON, JSONL and CSV export
- Concurrent jobs with shared outbound request limits
- Independent accounts, configurable roles, explicit crawl sharing and audit history
- Web administration for users, roles, limits, integration policy and service health

## Command line

All data commands require an account. Passwords are prompted interactively. For automation, use `--password-stdin` with a protected input source.

```bash
PYTHONPATH=src python3 -m bassoon --db bassoon.sqlite --user alice status
PYTHONPATH=src python3 -m bassoon --db bassoon.sqlite --user alice crawl https://example.com/ --pages 100
PYTHONPATH=src python3 -m bassoon --db bassoon.sqlite --user alice search JOB_ID "search terms"
PYTHONPATH=src python3 -m bassoon --db bassoon.sqlite --user alice export JOB_ID --format jsonl
```

Use `create` for a paused job, `run JOB_ID` to resume, and `revisit JOB_ID` to create a new comparison job. A running server owns job execution for its database. Other CLI processes can inspect or create paused jobs while it runs.

## Documentation

- [Architecture](docs/architecture.md)
- [Configuration and API](docs/configuration.md)
- [Security](docs/security.md)
- [Deployment and recovery](docs/deployment.md)
- [Migration plan](docs/multi-operator-migration.md)
- [Testing](docs/testing.md)

## Verification

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

Live HTTP tests require loopback sockets. Optional PDF and browser integrations require separate dependencies and security controls.
