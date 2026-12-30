# Architecture

## Components

`engine.py` coordinates asynchronous work. It claims durable frontier items in breadth-first order, waits for the current depth to finish, applies scope and robots policies, fetches responses, extracts content, and commits results. The depth barrier preserves shortest-path depth when requests finish out of order.

`network.py` performs bounded HTTP requests in worker threads. DNS results are checked and the connection is pinned to a validated address. TLS verifies the original hostname. Redirects are handled by the engine so scope, robots, and network checks apply to each hop.

`extract.py` contains MIME-based extraction functions and an extension registry. HTML extraction records titles, descriptions, headings, links, canonical hints, and JSON-LD. XML and feed extraction reject DTD and entity declarations. PDF extraction is optional. Register a trusted callable in `EXTRACTORS` to add a MIME type.

`storage.py` defines the storage protocol and SQLite implementation. The engine accesses storage through that boundary. SQLite uses WAL, transactions, unique frontier keys, lease tokens, and schema versioning. A stale token cannot commit work after recovery.

`service.py` provides application operations and streaming exports. `web.py` serves a loopback-only JSON API and dashboard. `cli.py` manages process ownership and command-line operations.

## Persistence

A crawl has a configuration and status. Frontier rows track URL, depth, attempts, lease ownership, eligibility, and outcome. Pages retain extracted data and a SHA-256 fingerprint. Links and fetch errors are stored separately. FTS5 indexes page title and text using SQLite triggers.

Fingerprints cover whitespace-normalized title and extracted text. Metadata-only changes do not change the fingerprint. The latest observation for each requested URL is compared with the new content to classify a page as new, changed, or unchanged. Each crawl retains its own page snapshot.

## Recovery and limits

The job-owning process holds an advisory lock next to the database. On startup it changes interrupted running jobs to paused and releases old leases. Resume is explicit. Successful page persistence, link discovery, and frontier completion share a transaction.

The page budget counts unique URLs first attempted, including failed or robots-blocked URLs. Retries do not consume additional page budget. The discovery limit bounds frontier entries. Reaching a page budget completes the job with any remaining pending entries retained for a later revisit. Depth zero includes only seeds.

## PostgreSQL migration

Implement the `Storage` protocol with equivalent transaction and lease semantics. Replace SQLite FTS5 search with PostgreSQL full-text indexes, and use row-level locking for claims. The current process lock and startup recovery assume a single owner. Distributed operation would require a separate ownership and lease design. No PostgreSQL backend is included.

## Extension points

Add a trusted MIME extractor to the registry, implement the fetcher protocol for alternative transports, or implement the storage protocol for another database. Keep network security and response limits in every transport. Browser rendering runs in a separate subprocess and remains disabled by default.
