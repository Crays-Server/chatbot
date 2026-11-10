# PostgreSQL production validation (Phase 1)

SQLite remains supported for development/tests. Production requires PostgreSQL; no existing calendar records or workbook cells are replaced. This phase introduces no AI, Redis, authentication, or cloud deployment.

## Changes and compatibility

- Live PostgreSQL exposed duplicate UNIQUE constraint names in the initial bootstrap. PostgreSQL uses those names for backing indexes and rejected creation. Revision 0001 now uses a copy of the frozen v1 metadata on PostgreSQL with unique names derived from all constrained columns. All columns, foreign keys, checks and unique rules are preserved. SQLite creation is unchanged. The historical migration required this bootstrap correction because a later revision cannot repair an initial migration that never succeeds. `schema_v1.py` is unchanged; already-applied revisions are not rerun or renamed.
- After a new PostgreSQL import reconciles, the importer advances only the `source_cells` and `calendar_days` SERIAL sequences, whose IDs are explicitly supplied. Reimports remain read-only reconciliation and do not reset sequences. Sequence advancement is not transactional in PostgreSQL; gaps after failures are harmless, and retries synchronize again. Never depend on gapless IDs.
- Engine configuration rejects unknown APP_ENV values (allowed: development, test, production), preserves URL connection options such as search_path while appending bounded timeouts, and hides bound SQL parameters from SQLAlchemy error representations. This does not replace general log redaction or prevent a driver from reporting offending values.
- Existing pool settings remain five connections per process, zero overflow, 15-second checkout/lock wait, 10-second connect timeout and 120-second statement timeout, with pre-ping. Size total database capacity against workers and administrative connections; this is not a throughput guarantee.

PostgreSQL sequence semantics: [official documentation](https://www.postgresql.org/docs/16/functions-sequence.html). Pool behavior: [SQLAlchemy documentation](https://docs.sqlalchemy.org/en/20/core/pooling.html).

## Reproduce integration and regression tests

Use the existing environment with requirements.txt installed, plus a running Docker engine:

```powershell
.\.venv\Scripts\python.exe scripts/test_postgresql.py
```

The runner starts a uniquely named `postgres:16` container on a dynamically allocated loopback-only port with a random password passed through the child environment. It waits for readiness, runs the entire pytest suite with PostgreSQL integration enabled, and removes only its generated container and volume in a finally block. No real password is printed or written to the repository. Docker administrators can inspect container environments; this is a disposable local test setup. The image tag follows the PostgreSQL 16 patch series; record the observed server version per run. A failed test makes the runner exit nonzero.

Alternatively set OMTC_POSTGRES_TEST_URL through a secret-backed environment and run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=reports/postgresql/regressions.xml
```

The integration URL must use postgresql+psycopg and point to a dedicated test database. The test role needs schema creation and backend-termination privileges for the pool-recovery test. Tests create unique schemas, constrain search_path to those schemas, and remove only those schemas. They never run downgrade against public/application tables. Without OMTC_POSTGRES_TEST_URL these explicitly optional integration tests skip; a skipped run is not Phase 1 validation. A configured but unreachable server fails the tests.

Coverage includes Alembic upgrade/idempotence and disposable downgrade, full workbook import/reconciliation/reimport, preserved correction source text, Unicode/JSON source fidelity through full reconciliation, sequence advancement, unique/FK/check enforcement, server timeouts, real lock contention, pool recovery after terminated idle connections, eight concurrent readers, concurrent verified reimports, changed-rule/corruption rejection, failed import rollback and retry, and HTTPS API follow-ups. Every structured query family is compared against read-only SQLite source facts in Tamil, Tanglish and English. HTTPS in TestClient is necessary because production session cookies are Secure.

The frozen 1,000-case HTTP corpus remains a separate SQLite regression suite, not a PostgreSQL load test:

```powershell
.\.venv\Scripts\python.exe -m qa_suite.run --label UNIQUE_PHASE1_LABEL
.\.venv\Scripts\python.exe -m pip check
```

## Development environment

Examples are documentation, not automatically loaded files:

```powershell
$env:APP_ENV = 'development'
$env:DATABASE_URL = 'sqlite:///calendar.local.db'
.\.venv\Scripts\python.exe -m uvicorn calendar_chat.api:app --host 127.0.0.1 --port 8000
```

See `.env.development.example`. Keep APP_ENV values exact; previously tolerated typos now fail explicitly.

## Production preparation

1. Provision a supported UTF-8 PostgreSQL database through an explicitly authorized operation. This phase provisions no cloud resources. Choose and validate TLS certificate requirements with the actual provider.
2. Use separate administrative migration/import credentials and a least-privilege serving role. Supply the connection URL through a shell, service manager or secret manager. Never commit it. `.env.production.example` shows verify-full TLS placeholders and is not runnable until replaced locally.
3. Back up the original workbook and any existing database before administrative changes. Prefer a new PostgreSQL database over changing the existing SQLite file. No automatic SQLite overwrite or bidirectional synchronization exists.
4. Set APP_ENV=production and DATABASE_URL to the administrative URL, then run:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m calendar_db CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx --report reports/database/postgres-import.json
.\.venv\Scripts\python.exe -m calendar_db CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx --report reports/database/postgres-reimport.json
```

5. Require IMPORTED followed by SKIPPED_VERIFIED with matching source identity and field reconciliation. Preserve reports. Never use downgrade to reset a populated production database.
6. After migration/import, an administrator can grant the serving role CONNECT on the database, USAGE on the application schema and SELECT on its application tables. The serving role does not need sequence writes or table mutation. Use separately managed role credentials; this code does not create roles or rotate passwords.
7. Start the existing API with the serving URL behind verified HTTPS/proxy configuration. Run API smoke tests and observe pool/timeouts. Do not deploy multiple workers until Phase 2 shared session support and distributed rate controls are ready.

Run one administrative migration/import process. Concurrent identical completed reimports serialize and verify. A racing request while the first import is RUNNING may be rejected rather than wait for completion. Interrupted RUNNING batches require manual inspection as documented in README; there is no automatic takeover. Changed workbook/rule versions still require a reviewed migration or fresh database.

## Backup, rollback and boundaries

Before deployment, validate a pg_dump/pg_restore recovery drill using the provider's supported tooling on a separate database. This phase does not claim a production backup/restore drill, hosted TLS verification, RDS validation, or sustained load benchmark. No existing SQLite database is promoted in place. Roll back an application release by restoring its previous code/configuration while retaining data; do not downgrade production tables to undo this change.

The original workbook has fixed 2025–2027 coverage, and no unsupported astronomical fields are added. Calendar source reconciliation is preserved. Self-hosted models, documents, tenant identity and enterprise deployment remain later phases.

## Execution evidence

Local validation date: 10 November 2026. Server observed: PostgreSQL 16.15 on Docker/Linux, accessed from Windows/Python 3.11.8 through Psycopg 3.3.6 and SQLAlchemy 2.0.55. The full suite passed 167 tests with zero failures/errors/skips and one existing deprecation warning. The separate frozen HTTP corpus passed 990 executable cases; six review and four blocked cases remain labeled separately. See [Phase 1 results](../reports/postgresql/PHASE1.md) and [full-suite XML](../reports/postgresql/regressions.xml). Tests validate this environment, not every PostgreSQL version or deployment configuration.
