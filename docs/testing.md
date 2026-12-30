# Testing

Run the full suite with

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

Tests cover v1 migration, password hashing, sessions, throttling, CSRF, role escalation, ownership, sharing, deletion, quotas, concurrent jobs and shared request limits. They also cover the original crawler, extraction, search and recovery behavior.

Live HTTP tests start a loopback server and skip when listening sockets are unavailable. GitHub Actions runs the suite across supported Python versions and validates the container configuration. Optional browser and PDF integrations need separate testing in their deployment environments.

Keep authorization checks in the workspace when adding API routes. Add tests for cross-account access and permission changes with each new operation.
