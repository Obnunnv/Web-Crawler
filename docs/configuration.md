# Configuration and API

## Deployment settings

| Environment variable | Default | Purpose |
|---|---|---|
| BASSOON_DB | bassoon.sqlite | SQLite database path |
| BASSOON_HOST | 127.0.0.1 | HTTP bind address |
| BASSOON_PORT | 8080 | HTTP bind port |
| BASSOON_PUBLIC_ORIGIN | Loopback HTTP origin | Exact browser origin |
| BASSOON_SESSION_SECONDS | 43200 | Absolute session lifetime |
| BASSOON_IDLE_SECONDS | 1800 | Idle session lifetime |
| BASSOON_TRUSTED_PROXIES | Empty | Comma-separated exact proxy IPs |
| BASSOON_CONTAINER_LOOPBACK | false | Permit loopback HTTP origin on a container bind |
| BASSOON_ALLOW_PRIVATE_CRAWLS | false | Allow administrators to enable private crawling |
| BASSOON_ALLOW_BROWSER | false | Allow administrators to enable browser rendering |
| BASSOON_LOG_LEVEL | INFO | Python logging level |
| BASSOON_USER | Empty | Default CLI username |

Remote origins require HTTPS. A non-loopback HTTP binding requires an explicit container loopback policy. Use it only when the host publishes the container port on loopback. The application trusts `X-Real-IP` only from configured proxy IPs.

## Permissions

Crawl permissions are `crawl.create`, `crawl.read`, `crawl.run`, `crawl.share`, `crawl.delete`, `crawl.private` and `crawl.browser`. Administrative permissions are `admin.users`, `admin.roles`, `admin.settings`, `admin.audit`, `admin.health` and `admin.migrate`.

The built-in Operator role has ordinary crawl permissions. The Administrator role has all permissions. Private and browser crawling also require deployment and administrator enablement. Administration does not grant access to another operator's crawl data.

## API

The browser receives an HttpOnly session cookie from `POST /api/login`. `GET /api/session` returns the current user and a CSRF token. Every POST requires the exact configured Origin and `X-Bassoon-Request: 1`. Authenticated POST requests also require `X-Bassoon-CSRF`. The login body contains username and password. Passwords and tokens must stay out of logs.

| Method | Path | Purpose |
|---|---|---|
| POST | /api/login | Sign in |
| POST | /api/logout | End the session |
| POST | /api/session/touch | Record user activity |
| POST | /api/profile | Update display name or password |
| GET, POST | /api/crawls | List or create accessible crawls |
| GET | /api/crawls/{id} | Read a crawl |
| POST | /api/crawls/{id}/start | Start or resume |
| POST | /api/crawls/{id}/pause | Pause |
| POST | /api/crawls/{id}/revisit | Create a new comparison |
| POST | /api/crawls/{id}/delete | Delete an owned, stopped crawl |
| GET, POST | /api/crawls/{id}/shares | Inspect or change owner grants |
| GET | /api/contacts | Available sharing recipients |
| GET | /api/crawls/{id}/stats | Progress, errors and sampled links |
| GET | /api/crawls/{id}/pages | Paginated page records |
| GET | /api/crawls/{id}/search?q=terms | Full-text search |
| GET | /api/crawls/{id}/export?format=jsonl | Stream JSON, JSONL or CSV |
| GET, POST | /api/admin/users | List or create accounts |
| POST | /api/admin/users/{id} | Change role, active state or password |
| GET | /api/admin/role-options | Assignable roles |
| GET, POST | /api/admin/roles | List or create roles |
| POST | /api/admin/roles/{id} | Edit a custom role |
| GET | /api/admin/permissions | Available permissions |
| GET, POST | /api/admin/settings | Resource limits |
| GET, POST | /api/admin/integrations | Deployment and integration policy |
| GET | /api/admin/health | Job and database status |
| GET | /api/admin/audit | Recent audit events |
| GET | /api/admin/operations | Recent operational events |
| POST | /api/admin/adopt-legacy | Assign unowned legacy crawls |
| GET | /healthz | Minimal unauthenticated health check |

Crawl creation accepts the `CrawlConfig` fields in `engine.py`. Seeds are required. Limits include depth, pages, discovered URLs, concurrency, per-origin concurrency, delay, retries, timeout and response bytes. Sharing accepts a user ID and permission `read`, `run` or null to revoke.

## Resource limits

Administrators can set maximum active jobs, active jobs per owner, simultaneous HTTP requests, pages per job and stored jobs per owner. Lowering active limits does not terminate existing jobs. Disabling an integration requests a pause for affected jobs.
