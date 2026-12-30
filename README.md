# Bassoon Crawler

A local-first web crawler with a durable SQLite frontier, full-text search, incremental revisits, and a browser dashboard. The core application uses Python's standard library.

## Quick start

Requirements are Python 3.12 or newer and SQLite with FTS5 enabled.

From the repository root, run the dashboard without installing dependencies.

```bash
PYTHONPATH=src python3 -m bassoon --db bassoon.sqlite serve
```

Open http://127.0.0.1:8080. Enter seed URLs, choose limits, and create a crawl. The dashboard shows progress, domain distribution, sampled link maps, errors, searchable pages, and page details. It supports pausing, resuming, revisiting, and exporting.

For an installed command, create a virtual environment and install the package.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
bassoon --db bassoon.sqlite serve
```

The editable installation uses setuptools as its build backend. Core runtime dependencies are empty.

## Command line

The examples below use the installed `bassoon` command. Without installation, prefix commands with `PYTHONPATH=src python3 -m bassoon` instead.

```bash
bassoon --db crawl.sqlite crawl https://example.com/ --depth 2 --pages 100
bassoon --db crawl.sqlite status
bassoon --db crawl.sqlite create https://example.com/ --pages 50
bassoon --db crawl.sqlite run JOB_ID
bassoon --db crawl.sqlite revisit JOB_ID
bassoon --db crawl.sqlite run NEW_JOB_ID
bassoon --db crawl.sqlite search JOB_ID "search terms"
bassoon --db crawl.sqlite export JOB_ID --format jsonl > pages.jsonl
bassoon --db crawl.sqlite export JOB_ID --format csv > pages.csv
```

`crawl` runs in the foreground and prints its job ID. `create` creates a paused job. Interrupt a foreground run with Ctrl-C, then use `run` to resume. `revisit` creates a separate paused job from the earlier frontier and preserves previous results. Run or start the new job to compare its content fingerprints.

## Capabilities

- Breadth-first crawling with depth, page-attempt, and discovery limits
- Per-origin spacing and concurrency, bounded HTTP responses, retries, and redirect validation
- Robots rules, declared sitemap indexes and gzipped sitemaps
- HTML metadata, headings, links, canonical hints, and JSON-LD
- XML, RSS, Atom, plain text, and optional PDF extraction
- SQLite persistence, crash recovery, FTS5 search, and change classification
- JSON, JSONL, and spreadsheet-safe CSV exports
- Optional JavaScript rendering with separately configured network isolation

The default scope is the seed hostnames. Subdomains are opt-in. External links are recorded but are not fetched. Canonical declarations are retained as hints and do not merge pages automatically.

## Optional integrations

PDF extraction requires the `pdf` extra.

```bash
python -m pip install -e '.[pdf]'
```

JavaScript rendering requires Playwright and its Chromium browser.

```bash
python -m pip install -e '.[browser]'
python -m playwright install chromium
```

Rendering also requires an independently isolated browser network and an egress proxy that blocks private, local, metadata, and other non-public destinations. Configure `BASSOON_BROWSER_PROXY` with the proxy URL and set `BASSOON_BROWSER_ISOLATED=1` only after enforcing those controls. Enable rendering per crawl. The environment variable is an operator assertion, not an isolation mechanism. See [security](docs/security.md).

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
python3 -m compileall -q src tests
```

The suite uses deterministic fetch fixtures and temporary databases. Live HTTP tests use loopback sockets and skip when the environment prohibits listening sockets. Browser rendering and PDF extraction require their optional dependencies and separate environment validation.

## Further documentation

- [Architecture and storage](docs/architecture.md)
- [Configuration and API](docs/configuration.md)
- [Security and deployment](docs/security.md)
- [Testing and development](docs/testing.md)

## Deployment boundary

The dashboard binds to loopback and is intended for one trusted local operator. A single job-owning process can use each database at a time. This application does not provide multi-user authentication or distributed crawling. Do not expose the dashboard directly to the internet.
