# Security

## Authentication

Passwords use salted PBKDF2-HMAC-SHA256 with 600,000 iterations. Sessions use random opaque tokens stored as hashes. Cookies are HttpOnly and SameSite Strict. HTTPS origins use Secure host-only cookies. Sessions expire at the absolute and idle deadlines. Background polling does not extend idle sessions. Password changes, disabling an account and changing its assigned role revoke its sessions. Editing a role updates permissions on the next request.

Login attempts are throttled per username and client address. HTTP requests also have bounded per-peer windows, body limits, socket timeouts and a thread limit. Mutations require an exact origin, a request header and a session CSRF token. The dashboard uses a restrictive script policy and renders crawled data as text.

## Authorization and audit

Every operator-facing data operation passes through the workspace authorization boundary. Sharing is explicit and revocable. Account and role administrators cannot grant permissions they lack. Built-in roles cannot be edited. Legacy adoption requires a separate administrative permission.

Audit records attribute account, crawl, sharing, settings and export actions to the acting user. Login failures are recorded without passwords. Audit access is privileged. Protect database files and logs as sensitive data.

## Network boundary

The crawler validates HTTP(S) destinations, pins connections to validated addresses, checks redirects and blocks non-public addresses by default. Network-level egress filtering remains necessary for deployment-specific internal routes and cloud services. Keep private crawling disabled on internet-facing deployments.

Private crawling requires a deployment flag, an administrative setting and the `crawl.private` permission. Browser rendering requires the corresponding three controls plus an installed browser extra, an isolated browser environment and a public-only egress proxy.

Set `BASSOON_BROWSER_PROXY` and `BASSOON_BROWSER_ISOLATED=1` only after enforcing OS-level isolation and blocking private, local and metadata destinations at the proxy. The assertion does not provision or verify isolation. Browser subprocesses and request interception alone provide no security boundary.

## Operational controls

Use HTTPS at a trusted reverse proxy for remote access. Keep the app port private. Configure exact trusted proxy addresses and have the proxy overwrite `X-Real-IP`. Apply edge rate limits, firewall rules, resource quotas and monitoring appropriate to the deployment.

Crawler content is untrusted. Response sizes, redirects, sitemap expansion and frontier growth are bounded. XML declarations of DTDs and entities are rejected. CSV cells are protected against common spreadsheet formula prefixes. PDF parsing runs in the application process and should be disabled or isolated for untrusted workloads.

The database and its backups contain sensitive crawled content and password hashes. Restrict filesystem access, protect backups and configure retention. Audit logs and operational logs may contain sensitive identifiers.

