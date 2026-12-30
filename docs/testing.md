# Testing and development

Run the complete suite from the repository root.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

Tests use temporary SQLite databases and deterministic fetchers. They cover URL handling, robots matching, scope, redirects, depth ordering, retries, sitemap limits, content extraction, FTS search, changes, recovery, pausing, API dispatch, CLI behavior, and CSV safety.

Live HTTP tests start a loopback server and require permission to listen on a local socket. They skip when the sandbox forbids it. Run the suite on a normal development machine or CI runner to exercise the live transport.

The browser and PDF extras are optional. Validate them separately in an environment with the dependencies installed. Browser tests require the isolation setup described in the security guide. The default suite checks that rendering refuses to run without that setup.

## Adding an extractor

Add a callable taking body bytes, content type, and URL. Return a dictionary containing at least title, text, and links. Register its MIME type in `EXTRACTORS`. Test malformed input and resource limits alongside normal cases.

## Database changes

Add a versioned migration and tests for upgrading existing databases. Preserve transaction boundaries around page writes, link enqueueing, and lease completion. Keep SQL inside the storage implementation so alternate backends can implement the same contract.

## Release checks

Run the full suite on supported Python versions, verify the dashboard on a local machine, and exercise the optional integrations in their supported environments before distributing a release. Benchmark with controlled sites and inspect memory and database growth.
