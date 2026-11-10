# Backup and recovery runbook

These are operator procedures and acceptance gates. Production backup/restore execution is not claimed from local tests. Preserve the original workbook and SQLite binary independently with the hashes recorded in the audit/completion report. Never use alembic downgrade or implicit import replacement to recover populated production data.

## PostgreSQL

Enable RDS automated backups (prepared retention: seven days), deletion protection and manual snapshots before releases. Use a dedicated backup role and TLS-verified connection settings through a secret manager. Export pg_dump custom-format archives with an approved client version and encrypted restricted storage. Restore with pg_restore into a **new** isolated database, run Alembic version checks, verify workbook hash/rule version, full importer reimport reconciliation, constraints and representative three-language queries, then validate serving permissions. Do not redirect traffic until these checks and application health pass. Keep the previous database available for deliberate rollback; never restore over the live database as an automatic repair.

An interrupted import can leave RUNNING. Confirm no importer is active, inspect locks/logs and source identity, then deliberately mark the stale batch FAILED through an administrative session before retrying. A changed workbook/rule version requires a reviewed migration or fresh database. Pool-backend loss, lock contention, rollback and retry have local PostgreSQL tests; they do not substitute for a restore drill.

## Documents, indexes and jobs

Enable S3 versioning, encryption, access restrictions and reviewed retention. Deletion creates a marker in a versioned bucket; older bytes remain until lifecycle/permanent deletion policy expires, so API deletion is not a legal-erasure guarantee. Restore approved object versions alongside matching knowledge metadata and hashes; never restore objects without their tenant/ACL/version records.

Treat SQL/object storage as canonical and Qdrant as a rebuildable index. Snapshot Qdrant to restricted encrypted storage and retain model/collection dimension/revision configuration. Restore into a new collection, reindex authorized documents, verify point identities and switch only after fixture and ACL checks. Never reuse a collection across changed embedding weights without explicit reindex. A stale/orphan vector cannot be read without a current authorized READY SQL chunk, but failed external deletion still needs cleanup. Inspect tombstoned documents and retry object/vector cleanup administratively; keep an audit trail.

SQS can redeliver jobs. PENDING claims are atomic; completed/extracted/deleted states are idempotent. FAILED jobs require explicit reindex after fixing the cause. PROCESSING after a crash requires checking the worker and lease timestamp before administrative recovery. Inspect the DLQ, validate document ID/version/tenant metadata, then requeue deliberately; do not automatically replay malformed or unauthorized jobs. Match queue visibility with actual embedding/extraction time and monitor lease-expiry failures.

## Redis and application rollback

Redis stores private expiring session state, derived query vectors and rate counters. Use encrypted private endpoints, ACLs, memory limits and monitoring. Missing session keys create fresh context; Redis outage fails affected operations closed rather than creating divergent local sessions. Recovery may lose conversational context while preserving canonical calendar/document records. Do not restore old cache keys as authoritative knowledge or permissions.

Rollback an application release by selecting the prior immutable image and configuration after checking migration compatibility. Revision 0002 is additive; calendar tables are unchanged. Preserve private knowledge tables when rolling back to a calendar-only release. Do not delete volumes or retained cloud resources as routine rollback. Record incident time, request IDs, sanitized error codes and recovery verification. Define and test RPO/RTO from an actual drill; no numeric production recovery SLA has been measured.
