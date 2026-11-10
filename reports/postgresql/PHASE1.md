# Phase 1: PostgreSQL production support

Date: 10 November 2026. Scope: local PostgreSQL compatibility and production configuration; no hosted deployment, Redis, or AI work.

## Implemented

- Real PostgreSQL integration tests and disposable Docker full-suite runner.
- PostgreSQL bootstrap correction for duplicate UNIQUE index names, using copied metadata; frozen schema_v1 and SQLite bootstrap unchanged.
- Sequence synchronization after reconciled imports with explicitly supplied source/day IDs.
- Validated environment names, preserved URL options, and hidden SQL parameters.
- Development/production environment examples and PostgreSQL migration/operations documentation.

No dependencies were added. PostgreSQL 16.15, Psycopg 3.3.6, SQLAlchemy 2.0.55 and existing Python 3.11.8 were used. The local image runs on Docker/Linux; the client/test suite runs on Windows.

## Validation

The final disposable-container run passed **167 tests, 0 failures, 0 errors, 0 skips**, with one existing Starlette/httpx TestClient deprecation warning, in 205.42 seconds. This includes the original 152 regressions, 10 real PostgreSQL cases and 5 configuration cases. Evidence: `regressions.xml`. Command: `.\.venv\Scripts\python.exe scripts/test_postgresql.py`. The runner exited zero and removed its own container/volume.

The separate existing HTTP corpus passed 990 executable cases, with zero failures/errors, six review cases and four blocked cases. Evidence: `../quality1000/postgresql-phase1-20261110.json`, `.md` and `-failures.json`. The frozen corpus's historical blocked/review labels are unchanged; they do not incorporate the new PostgreSQL tests and must not be interpreted as new test failures.

Integration coverage: migrations; import/reimport and all-field reconciliation; source provenance; sequences; constraints; lock timeouts; pool recovery; concurrent reads and reimports; all query families in three languages compared to read-only SQLite; HTTPS API follow-ups; changed-rule/corruption rejection; rollback/retry; disposable downgrade. `pip check` passed. Python compilation and staged whitespace checks passed.

Initial live execution reproduced the bootstrap duplicate-name failure, which compilation alone had missed. The first API follow-up test used HTTP with production Secure cookies and therefore lost session continuity; the corrected test uses HTTPS. No existing test was removed or disabled. Intermediate failed runs are diagnostic history, not completion evidence.

## Preservation and limitations

Original source hashes remain:

- SQLite: `0974e3ff058360c345299ea6bb869f34c908415c18e1c39e557ad5c8f1f3d6c6`.
- Workbook: `79af61509ca85efc68ff8d5660611884e674a4a257aecf3d95d6520ef2021ef9`.

The original SQLite database/workbook were not migrated, rewritten or replaced. No existing constraints were removed. Only disposable PostgreSQL schemas/containers were used for writes, downgrade and backend-failure tests.

This does not validate hosted provider TLS, production backup restoration, every PostgreSQL version, long-duration load, or multi-worker sessions. The API still has process-local sessions/rate limits; Phase 2 has not started.

The preceding Git commit tracked only the Phase 0 audit. Existing touched source files therefore appear as additions in this phase's staged diff. Only files changed/created for Phase 1 are staged; unrelated existing source, workbook, audit assets and historical reports are preserved without broad staging. This remains a selective history, not a complete source checkout. Test XML and this completion report are included as phase evidence.
