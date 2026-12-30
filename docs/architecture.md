# Architecture

## Application boundaries

The browser uses static HTML, CSS and JavaScript served by the backend. `web.py` handles HTTP, cookies, CSRF, host checks and request limits. `identity.py` manages accounts, roles, sessions and audit records. `workspace.py` enforces resource permissions for both web and CLI operations.

`service.py` owns crawl execution, resource limits and streaming exports. Multiple jobs run in separate threads with their own asynchronous event loops. A shared gate coordinates total requests and per-origin spacing across jobs. The crawling engine, extraction modules and network transport remain independent of HTTP authentication.

## Persistence

SQLite uses WAL, transactions, FTS5 triggers and versioned migrations. The schema stores users, roles, session hashes, audit events, settings, ownership and explicit sharing grants alongside crawl data. Fingerprint observations are scoped by owner. A revisit retains previous snapshots and creates a new job owned by the requesting operator.

A process lock protects job ownership and recovery. One application process may run jobs for a given SQLite database. On startup, interrupted jobs become paused and stale leases are released. The operator resumes them explicitly.

## Authorization

Every crawl has an owner. An operator needs the relevant role permission and ownership or an explicit share. Read grants permit inspection and export. Run grants additionally permit start and pause. Only the owner can share or delete a crawl. Administrators have no automatic access to other operators' crawl content.

Built-in roles are immutable. Custom roles may contain a subset of defined permissions. Administrators can grant and manage only permissions they themselves hold. The final built-in administrator cannot be disabled or demoted.

## Scaling

The storage protocol separates the crawler from SQLite. A PostgreSQL backend would need equivalent ownership, authorization, search, transactions and lease semantics. Multiple application replicas also need distributed ownership, global rate limits and coordinated recovery. This release supports concurrent operators in one service process, with a private SQLite volume.

## Extension points

Register a trusted MIME extractor in `EXTRACTORS` or implement the fetcher protocol. Optional browser rendering requires independent network isolation. Keep authentication and authorization at the workspace boundary when adding routes.
