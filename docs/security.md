# Security and deployment

## Local deployment

Run `bassoon serve` on the machine where the database lives. The dashboard binds to 127.0.0.1 and is intended for a trusted local operator. Host validation, a per-process mutation token, and browser security headers reduce cross-site request risks. They do not provide user authentication. Do not expose this service to a shared network or the internet.

Keep the database and its WAL files in a private directory. Crawled content and URLs may contain sensitive information. Back up using SQLite's online backup facilities or stop the application before copying database files. Apply retention and disk quotas appropriate to the sites being crawled.

## Network safety

Only HTTP and HTTPS URLs are accepted. The HTTP fetcher rejects non-public addresses and common IPv6 transition ranges by default. It checks all DNS answers and connects to a validated address. TLS certificates are verified against the requested hostname. Redirects are checked individually. Nonstandard ports are blocked unless private access is explicitly enabled.

Use an operating-system or network egress firewall as an additional boundary, especially in cloud environments. Application address checks cannot identify every deployment-specific internal route or public-address service. Private-network access is intended only for trusted targets.

Robots rules are applied to page requests. Unavailable robots files generally fail closed except for missing files. Sitemap discovery is bounded and restricted to the declaring origin. Respect site terms, authorization, and request budgets.

## Untrusted content

Response sizes, redirects, timeouts, sitemap expansion, and frontier growth are bounded. XML DTDs and entity declarations are rejected. The dashboard inserts crawled strings as text. CSV exports neutralize cells that could be interpreted as spreadsheet formulas. Treat all exported data as untrusted.

Optional PDF parsing runs in the application process. Use OS-level resource limits or disable PDF support for untrusted workloads. Optional browser rendering runs in a subprocess with a time limit. A subprocess alone is not a security sandbox.

## Browser isolation

Configure a browser worker environment with OS-level egress restrictions and a proxy that independently resolves and blocks non-public destinations. Block direct browser network access, including loopback and metadata endpoints. Browser routing is defense in depth and cannot replace the network boundary. Service workers are blocked and browser navigation is restricted.

After establishing isolation, set `BASSOON_BROWSER_PROXY` to the proxy URL and `BASSOON_BROWSER_ISOLATED=1`. Install the browser extra and Chromium, then enable JavaScript rendering for a crawl. If the proxy or isolation assertion is missing, rendering fails closed. The application does not provision or verify the external isolation controls.

## Operational limits

Only one process may own crawling jobs for a database. The dashboard and foreground crawl commands share the same lock. Read-only status, search, and export commands can run concurrently. Multi-tenant access, authenticated remote hosting, and distributed workers require additional security and coordination work.
