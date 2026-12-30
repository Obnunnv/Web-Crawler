# Configuration and API

## Crawl settings

The dashboard provides common settings and an advanced section. The API accepts a JSON object matching `CrawlConfig` in `src/bassoon/engine.py`.

| Setting | Default | Meaning |
|---|---|---|
| seeds | Required | One to 100 HTTP(S) URLs |
| max_depth | 3 | Maximum link depth, with seeds at zero |
| max_pages | 1000 | Unique URLs attempted |
| max_discovered | 100000 | Maximum frontier entries |
| concurrency | 10 | Concurrent page tasks |
| per_origin | 2 | Concurrent requests per origin |
| delay | 1.0 | Minimum seconds between starts per origin |
| retries | 3 | Additional attempts for transient failures |
| timeout | 20 | HTTP socket timeout in seconds |
| max_bytes | 5000000 | Maximum response and decoded body size |
| subdomains | false | Include subdomains of seed hosts |
| allow_private | false | Permit private destinations for trusted local testing |
| user_agent | MiniatureBassoon/0.1 | HTTP identification and robots matching |
| headers | {} | Extra request headers |
| sitemaps | true | Discover same-origin sitemaps declared in robots.txt |
| render_js | false | Enable optional browser rendering |

Authentication, cookies, host overrides, and hop-by-hop headers are restricted. Cross-origin redirects are blocked when custom headers are configured. Do not put secrets in crawl configuration.

## Local API

The dashboard uses the following endpoints. All mutating requests require the `X-Bassoon-Token` header obtained from the dashboard's meta element. The service checks the Host and Origin headers.

| Method | Path | Purpose |
|---|---|---|
| GET | /api/crawls | List jobs |
| POST | /api/crawls | Create a paused job |
| GET | /api/crawls/{id} | Read job configuration and status |
| POST | /api/crawls/{id}/start | Start or resume |
| POST | /api/crawls/{id}/pause | Request a pause |
| POST | /api/crawls/{id}/revisit | Create a paused revisit |
| GET | /api/crawls/{id}/stats | State counts, changes, domains, errors, and sampled links |
| GET | /api/crawls/{id}/pages?limit=25&offset=0 | Inspect page records |
| GET | /api/crawls/{id}/search?q=terms | Search title and text |
| GET | /api/crawls/{id}/export?format=jsonl | Stream JSON, JSONL, or CSV |

The search endpoint treats words as literal terms combined with AND. It does not expose raw FTS query syntax. Page listings are capped at 100 records per request.

## Incremental crawling

Create a revisit from a previous job, then start it. The new job inherits the original configuration and frontier. It re-fetches URLs and also discovers new links within the configured limits. Changed, unchanged, and new counts appear in the dashboard. Revisit does not infer deletion from a failed request or missing link.
