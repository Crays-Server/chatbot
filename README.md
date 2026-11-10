# Om Tamil Calendar

The existing calendar engine now has an optional private-document hybrid layer: Redis sessions, verified JWT/tenant permissions, PDF/article ingestion, local/S3 storage, local/SQS jobs, Qdrant hybrid retrieval, reranking, a configurable self-hosted model provider, grounded citations and a source-management UI. Calendar facts remain deterministic SQL reads. Safe defaults leave private knowledge/model services disabled.

See [current architecture](docs/ENTERPRISE_ARCHITECTURE.md), [implementation status and evidence](reports/enterprise/IMPLEMENTATION_STATUS.md), [deployment and budget assumptions](docs/AWS_DEPLOYMENT.md), and [PostgreSQL validation](docs/POSTGRESQL_MIGRATION.md). Live Qwen/BGE quality, hosted identity acceptance and AWS deployment remain pending; local fixture models do not establish production AI quality.

The [semantic understanding layer](docs/SEMANTIC_UNDERSTANDING.md) separates primary actions from festival/date/Rasi entities and resolves answer references through SQL/Python. A real configured endpoint is required for LLM understanding; local deterministic composition is explicitly labelled and supports only unambiguous known actions.

Run the complete local infrastructure regression suite with `.\.venv\Scripts\python.exe scripts/test_enterprise.py` after installing `requirements-qa.txt` and `requirements-aws.txt`. Docker must be available. All test services are disposable and loopback-only. The original workbook and existing SQLite binary are retained unchanged.

The [1,000-case quality suite](docs/QUALITY_SUITE.md) runs against the actual local API with independent source fixtures. See [final results](reports/quality1000/enterprise-final-20261110.md). Run it repeatedly with `.\.venv\Scripts\python.exe -m qa_suite.run`; it chooses a unique report label automatically.

The original calendar delivery provides deterministic Tamil, Tanglish and English text chat. Its workbook and imported records remain unchanged. Historical multilingual reports describe that calendar foundation; current optional AI modules and their measured limits are documented above. No voice or astronomical calculation engine has been introduced.

To run the chat after the database setup below:

```powershell
$env:APP_ENV = 'development'
$env:DATABASE_URL = 'sqlite:///calendar.local.db'
.\.venv\Scripts\python.exe -m uvicorn calendar_chat.api:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. API documentation is at `/docs`. The database instructions below describe the completed database foundation; the historical database approval boundary has been superseded by the subsequent explicit multilingual implementation request.

The historical multilingual bug-fix report documents session-scoped follow-ups, confirmed Tithi/Nakshatra end times and corrected festival filters. Default development session memory serves one worker; configured Redis sessions share context across workers. The original workbook and imported database remain unchanged.

## Windows setup

Run in PowerShell from `D:\chatbot`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:APP_ENV = 'development'
$env:DATABASE_URL = 'sqlite:///calendar.local.db'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m calendar_db CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx --report reports/database/import.json
.\.venv\Scripts\python.exe -m calendar_db CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx --report reports/database/reimport.json
.\.venv\Scripts\python.exe -m pytest -q --junitxml=reports/database/tests.xml
.\.venv\Scripts\python.exe scripts/database_report.py
```

The supplied local database has already been migrated and imported. Running the same import verifies every raw and normalized field and returns `SKIPPED_VERIFIED` without adding records. Every source cell within worksheet dimensions is retained, including header cells, null cells and trailing formatted blank rows.

`.env.example` documents environment settings; files named `.env` are not automatically loaded. Set variables in your shell, service manager or secret manager. Never commit credentials. Production refuses SQLite. The virtual environment's exact installed versions are recorded in `reports/database/dependencies.txt`.

## PostgreSQL deployment

PostgreSQL 16 has been exercised through a disposable local Docker test environment. Hosted production, provider TLS and sustained capacity still require deployment-specific validation. Provision a PostgreSQL server with a supported version (Windows installer, container or managed service), install client tools, create a dedicated UTF-8 database and role, and restrict network access appropriately. Set a secret-backed connection URL:

```powershell
$env:APP_ENV = 'production'
# Replace placeholders locally, URL-encoding special characters in credentials.
$env:DATABASE_URL = 'postgresql+psycopg://calendar_app:REPLACE_LOCALLY@localhost:5432/om_tamil_calendar'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m calendar_db CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx --report reports/database/postgres-import.json
.\.venv\Scripts\python.exe -m calendar_db CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx --report reports/database/postgres-reimport.json
```

Use verified TLS settings required by your hosting provider. Production configuration sets a pool of 5 with no overflow, a 15-second pool/lock wait, 10-second connection timeout and 120-second statement timeout. Import is a bounded, administrative workload. No application throughput claim is made. Run `.\.venv\Scripts\python.exe scripts/test_postgresql.py` for real PostgreSQL migration/import/constraint/query tests and the regression suite.

## Files and rules

- `calendar_db/schema_v1.py`: immutable initial SQLAlchemy schema used by migration `0001`.
- `migrations/`: Alembic revision and environment; no automatic table creation in the importer.
- `calendar_db/importer.py`: source validation, normalization, transactional import and exhaustive reconciliation.
- `calendar_db/settings.py`: environment-backed engine configuration and SQLite foreign-key enforcement.
- `scripts/inspect_workbook.py`: reproducible Phase 1 audit.
- `scripts/database_report.py`: regenerate mapping, quality findings and completion report from the imported database.
- `tests/test_database.py`: actual workbook import, repeat import, source preservation, normalization, rollback and constraint tests.
- `reports/phase1/`: original inspection outputs; historical questions there are superseded by the confirmed import rules.
- `reports/database/`: current completion report, full mapping, ER diagram, import/reimport results, quality issues and test evidence.

Numeric Gregorian components form the unique canonical date. Tamil values remain source values; no astronomical validation or calculations are performed. Rasi identifiers follow the exact approved order. Original prediction text is stored verbatim alongside a trimmed field. Raw values retain Unicode, punctuation, leading zeros present in strings, whitespace, Excel data types and number formats. Source formatting is recorded but the database does not reconstruct Excel display text. No data already lost during upstream workbook cleaning can be recovered.

Timing text is trimmed only in normalized fields. `-` and `_` become null timing values with `NO_TIMING`, with normalized marker `-`. Actual null/blank remains `MISSING`, never a placeholder. Timing `A` is `AFTER`, `F` is `FULL_DAY`. Yogam codes expand to Siddha/Amrita/Marana in their own domain. Morning/Evening are labels; no AM/PM, rollover or start/end boundary is inferred. Only `FINAL DATA!Z980` and `FINAL DATA!AB1035` receive approved corrections, guarded by exact original values and recorded with before/after audit entries. No other apparent typo is corrected.

Festival cells are whole labels, never split at commas; seven whitespace-only source festival cells stay in raw storage but create no named event. `IMP DAYS` becomes a separate important-day label kind. Blank applicability is `UNMARKED`, meaning unknown/unmarked rather than false. No inauspicious timing entity is populated or created because the corresponding verified fields do not exist; no fasting or missing Panchangam values are fabricated.

All 46 source columns have database mappings. Configuration dictionary, quality-report and note sheets are fully retained in `source_cells`; intent, alias and routing sheets also have exact structured copies. Missing routing rows remain warnings rather than invented configuration. Each child value references its original cell; calendar fields trace through batch + FINAL DATA + source row + `column_mappings`. Two-cell event/timing pairs retain both cell references.

## Transactions, conflicts and recovery

A durable `import_batches` record precedes the atomic source/entity transaction. Validation or reconciliation failure rolls back that transaction; a separate transaction records FAILED status and an `IMPORT_FAILED` audit entry. An identical completed source hash + rule version triggers full reconciliation and skips writes. It refuses a corrupted database. A changed source or rule version is rejected if calendar data already exists; no implicit merge, update or arbitrary winner is allowed. A failed batch may be retried; its failure audit remains. Structural preflight rejections (unrecognized workbook/formulas/correction preconditions) are recorded in the CLI's failure report before creating a batch.

PostgreSQL serializes administrative imports with table locks. Unique keys also reject races. Do not run concurrent migrations. A process crash can leave RUNNING status: first verify that no importer remains active, inspect the database and logs, then deliberately mark the stale batch FAILED through an administrative SQL session before retrying. There is no automatic takeover. The initial failure timestamp is retained; successful retry sets completion time. Use a single administrative importer process for SQLite.

To rebuild safely without deleting data, select a **new database filename/name**, run migrations, and import the unchanged workbook. Keep the previous database for review. `alembic downgrade base` removes all application tables and is destructive; use it only on a disposable database with explicit intent. Tests exercise downgrade only on temporary databases. For PostgreSQL backups/restores use `pg_dump`/`pg_restore` appropriate to your provisioned server and verify restoration separately; no backup/restore execution is claimed here.

The workbook was never edited, so restoration is unnecessary. Its verified SHA-256 is `79af61509ca85efc68ff8d5660611884e674a4a257aecf3d95d6520ef2021ef9`. Retain an independent backup of this file; the database preserves cell values and formats, not an archival replacement for every XLSX object. PostgreSQL verification remains separate from the completed SQLite validation. The multilingual feature adds read-only queries and separate dictionary files without changing this database import contract.
