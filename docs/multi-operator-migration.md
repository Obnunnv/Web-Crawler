# Multi-operator migration

## Prior architecture

The v1 API exposed all crawls to a single local operator. The database had no owners, fingerprints were global, and a single job ran at a time. The loopback token protected mutations from cross-site requests but provided no account authentication.

## Migration stages

1. Schema v2 adds identities, roles, sessions, grants, audit events and settings. Existing crawls remain unowned until an administrator explicitly adopts them. Fingerprint observations are rebuilt for the receiving owner.
2. Web and CLI operations use the same workspace authorization boundary. Session cookies and CSRF checks protect the browser API.
3. The service runs bounded concurrent jobs and shares request limits across event loops. Recovery remains under a single process lock.
4. Static frontend assets support account management, sharing, resource settings, integration policy, health and audit views. Compose provides local and HTTPS deployments.
5. Tests cover ownership, privilege boundaries, migration, concurrency and HTTP behavior.

## Rollback

Stop the old application and back up the v1 database before opening it with v2. A rollback requires restoring that backup with the old version. The old version cannot read the upgraded schema.

## Future scaling

A PostgreSQL implementation and distributed worker coordination remain future work. The current service is designed for multiple operators on one deployment and one SQLite owner process.
