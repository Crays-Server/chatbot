# Om Tamil Calendar: Phase 0 architecture audit

Audit date: 10 November 2026 (Asia/Calcutta). Scope: repository inspection and baseline verification only. No application behavior, dependencies, migrations, workbook, or imported records were changed. Phase 1 requires the owner's review and approval.

## Executive assessment

The application is a functioning, deterministic multilingual calendar service with unusually strong workbook provenance and regression coverage. Evolve it as a modular FastAPI application; retain its calendar engine as the authority for structured facts. Enterprise authentication, shared state, document ingestion, retrieval, and model inference are absent. Production readiness cannot be inferred from local SQLite tests or PostgreSQL DDL compilation.

The primary engineering risk is integrating private-document AI without weakening calendar authority, source fidelity, or tenant isolation. The current system is suitable as the structured branch of the proposed platform, not yet as the complete enterprise platform.

## Inspection scope and project structure

Inspected the runtime modules, schema and migration, importer, resources, frontend, dependency configuration, test implementations, QA runner/oracle/checks, operational scripts, existing documentation and historical reports. No AGENTS.md was found in the workspace. No Dockerfile, Compose configuration, CI workflow, infrastructure-as-code, formatter configuration, or static-analysis configuration was found outside the virtual environment and historical reports.

```text
calendar_chat/              FastAPI application and deterministic chat
  api.py                    Application factory, models, routes, middleware
  service.py                Intent/slot orchestration and rendering
  repository.py             Parameterized SELECT queries and source checks
  language.py               Unicode normalization, language/date grammar
  translation.py            Exact verified terminology mappings
  conversation.py           Process-local expiring conversation state
  event_time.py             Source-backed end/transition clock handling
  limits.py                 ASGI body cap and per-IP fixed-window limits
  resources/                aliases.json and terminology.json
  static/                   index.html, chat.js, styles.css
calendar_db/                SQLAlchemy schema, configuration, importer, CLI
migrations/                 Alembic environment and revision 0001
tests/                      Database, language, API, conversation regressions
  chatbot/cases/            Frozen 1,000-case corpus and source fixtures
qa_suite/                   Real HTTP runner, independent oracle, checks,
                            corpus generation, reporting, performance tools
scripts/                    Workbook inspection, reports, HTTP smoke checks,
                            fine-tuning dataset preparation
docs/                       Multilingual, quality, and security documentation
reports/                    Historical evidence and fresh audit test outputs
artifacts/finetune/          Prepared JSONL and manifest; no trained model
calendar.local.db           Imported SQLite database
CALENDAR_...READY.xlsx       Original authoritative workbook
audit_api.py, audit/         Separate YouTube audit utility and output assets
.venv/                      Existing Python environment
```

`audit_api.py` uses an environment-provided YouTube API key and is unrelated to chatbot runtime. It was inspected, not executed. Existing archived backups/reports are historical material rather than an alternate runtime implementation.

## Current architecture and request flow

```mermaid
flowchart TD
    Browser[HTML/CSS/JavaScript] -->|POST /api/chat| Limits[ASGI body/rate limits]
    Limits --> API[FastAPI and Pydantic validation]
    API --> Sessions[Process-local SessionStore]
    Sessions --> Service[ChatService]
    Service --> Parsing[Language, date, intent and slot rules]
    Service --> Repository[SQLAlchemy Core Repository]
    Repository --> Database[(SQLite locally / PostgreSQL support)]
    Repository --> Reconciliation[Festival source reconciliation]
    Service --> Timing[Source-backed timing context]
    Service --> Rendering[Local terminology and templates]
    Rendering --> Browser
    Workbook[Unchanged workbook] --> Importer[Administrative transactional importer]
    Importer --> Database
    Migration[Alembic revision 0001] --> Database
```

At startup `create_app()` creates an engine, repository, service, and session store. The repository requires exactly one completed import, validates configured source-column references and nonempty calendar coverage, and loads intent/alias metadata. It does not perform a full import reconciliation at every startup. Imported routing metadata is loaded, but actual handler dispatch remains explicit Python branches in `service.py`.

Synchronous API handlers run through FastAPI's thread pool. The service normalizes a separate copy of the question, detects language, matches configured phrases/entities, parses dates, resolves compatible context, queries SQL, builds timing context, and renders local templates. Missing/ambiguous slots ask for clarification. Unsupported data remains unavailable. Relative dates use Asia/Kolkata. There is no LLM, embedding model, vector search, external translation service, or astronomical calculation engine.

Supported families: daily calendar, Panchangam, Tithi, Nakshatra, Yogam, festivals, important days, Nalla/Gowri timings with period filters, Muhurtham, Vasthu, Kari, Chandrashtamam, Rasi Palan, greetings/help/reset. Fasting and absent inauspicious/other unsupported fields are not fabricated.

## API and frontend contract

| Route | Behavior |
|---|---|
| GET / | Static chat page |
| GET /static/* | Frontend assets |
| POST /api/chat | Validated calendar conversation |
| GET /docs, /redoc, /openapi.json | Default FastAPI documentation/schema |

Request: strict object with `message` (1–1,000 characters, visible content required) and `language` (`auto`, `ta`, `tanglish`, `en`). Extra fields are forbidden. Response fields are `answer`, `status`, `intent`, `detected_language`, `response_language`, `original_query`, `normalized_query`, `data`, `display`, `diagnostics`, and `conversation`.

Semantic outcomes generally use HTTP 200 with status values such as ok/clarification/no_results/out_of_range/unavailable. Invalid inputs return 422, oversized bodies 413, throttling 429 with Retry-After, and caught backend errors a generic localized 503. The explicit 503 payload currently omits `conversation`; future consistent error handling must account for existing clients. Middleware failures may have a smaller error shape.

The frontend posts JSON with same-origin credentials, maintains history only in the current DOM, disables duplicate submission, aborts after 15 seconds, and displays source records/diagnostics. It uses textContent rather than injecting answer HTML. Mobile CSS exists; this audit did not execute a visual browser review. No document citation UI, authentication flow, streaming protocol, persistent browser history, or upload interface exists.

## Database structure and integrity

There are 13 application tables; Alembic also maintains its version table.

| Tables | Responsibility |
|---|---|
| import_batches | Source hash, rule version, status and reports |
| source_cells | Original cells, coordinates, types and number formats |
| calendar_days | Canonical unique Gregorian date and source calendar fields |
| panchangam_events | Ordered Tithi/Nakshatra/Yogam values and timing references |
| festivals | Whole festival/special-day or important-day labels |
| rasi_palan | Original and trimmed predictions, fixed Rasi identifiers |
| auspicious_timings | Nalla/Gowri kind, morning/evening, timing status |
| daily_observances | Source values and marked/unmarked status |
| chatbot_intents, query_aliases | Imported intent definitions and aliases |
| intent_column_mappings, column_mappings | Imported routing and 46-column provenance |
| data_quality_issues | Corrections, warnings and failed-import audit entries |

One import batch owns source cells, dates, configuration and quality records. Each calendar date owns its detail rows. Child values reference source cells; event/timing pairs can reference two cells. Unique keys/checks cover dates, source coordinates, Rasi range, event sequence/kind, timing status and value compatibility. SQLite enables foreign keys per connection. Cross-record provenance consistency also relies on application reconciliation, not solely SQL constraints.

`schema_v1.py` is deliberately immutable and imported by revision 0001. Future schema work must add migrations rather than edit that historical definition. Downgrade removes application tables and must only run on disposable databases under explicit intent. Tests exercise downgrade on temporary databases.

The importer validates exact sheet structure, 46 headers, approved correction preconditions, dates, flags, mappings and fixed 2025–2027 coverage (1,095 dates). It hashes the parsed bytes, retains raw cells, projects entities, inserts in batches and reconciles all expected fields before commit. A durable import-batch record precedes the atomic data transaction; failures roll back data and record FAILED separately. Identical imports reconcile before returning SKIPPED_VERIFIED; changed data/rules cannot silently replace populated dates. PostgreSQL branches use table locks; live concurrent PostgreSQL behavior remains untested. Crash recovery for a stale RUNNING batch requires deliberate administrative inspection.

Chat repository operations are SELECT-only, but deployment does not currently enforce a separate read-only database role. Queries use bound parameters. Daily detail reads cap at 50; festival searches retrieve 51 to detect display truncation at 50. Festival requests reconcile the requested source window before asserting occurrences or absence. This extra verification can read the whole date window even though displayed results are bounded.

Event-time handling parses explicit AM/PM source clocks, preserves references, handles confirmed ordering across midnight and checks the next day's first matching event for supported transitions. Source-clock timezone remains unknown; naive timestamps must not be relabeled UTC. This is separate from the timezone used for relative query dates.

## State, language and operational behavior

SessionStore retains preferred/detected language, pending query, last completed query, dates/Rasi/festival slots and timing filters. A random opaque HttpOnly cookie identifies state; SameSite is strict, path is /api/chat, and Secure is enabled when APP_ENV exactly equals production. Idle TTL is 1,800 seconds, with at most 1,000 sessions per instance and per-session locks. Restarts lose state; workers/replicas do not share state. Cleanup is request-triggered. The limiter similarly has per-process state (default 120/IP/60 seconds, 10,000 client entries) and an 8,192-byte body cap. Forwarded IP headers are not used by limiter code; proxy/server trust configuration still needs review.

Local dictionaries provide three-language labels and exact-value translations. Conflicting verified mappings fail validation. Unknown translations retain source text with diagnostics; free-form Rasi prose lacks approved Tamil/English translations. Alias changes require regression testing. Broad language understanding and Tanglish embedding quality have not been measured because no embedding system exists.

Environment settings are DATABASE_URL, APP_ENV and CHAT_RATE_LIMIT. Files named .env are not automatically loaded. Production rejects non-PostgreSQL databases. PostgreSQL settings: pool 5, no overflow, 15-second pool wait, 10-second connect timeout, 120-second statement timeout and 15-second lock timeout. Production mode depends on an exact environment string; invalid/missing environment values are not centrally rejected. TLS verification depends on the supplied database connection configuration, not enforced policy in application code.

## Fresh test baseline

Executed using the existing Python 3.11.8 virtual environment on 10 November 2026:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=reports/architecture-audit/pytest.xml
.\.venv\Scripts\python.exe -m qa_suite.run --label architecture-audit-20261110
.\.venv\Scripts\python.exe -m pip check
```

Pytest produced **152 passed, 0 failures/errors/skips, 1 deprecation warning**, in 80.14 seconds. Evidence: `reports/architecture-audit/pytest.xml`. The HTTP corpus produced **990 passed, 0 failed/errors, 6 review, 4 blocked**, out of 1,000 cases. Thus 990/990 executable cases passed, not all 1,000 cases. Categories: calendar 200, conversation 150, domain 200, language 300, integrity/API/security 140 executable plus the 10 unresolved cases. Evidence: `reports/quality1000/architecture-audit-20261110.json`, `.md`, and `-failures.json` (empty).

The suite uses real Uvicorn HTTP, a read-only SQLite snapshot, independent expected records/source cells, controlled request-local clocks only in the QA server, and disposable fault-injection databases. Functional QA disables rate limits in that QA app; dedicated tests exercise limits separately. The existing suite is evidence of defined behavior, not exhaustive security assurance or astronomical correctness. The pytest suite covers real workbook import/reimport, raw-cell fidelity, rollback, constraints, migration round trips, PostgreSQL DDL compilation, language equivalence, conversation isolation/expiry, timing boundaries, validation and SQL-error handling.

`pip check`: no broken requirements found. One Starlette/httpx TestClient deprecation warning is present; resolve through a tested compatibility change in a later phase, not dependency installation during this audit.

Installed relevant versions: FastAPI 0.161.1, Starlette 1.9.0, Pydantic 2.14.1, Uvicorn 0.54.0, SQLAlchemy 2.0.55, Alembic 1.20.1, Psycopg 3.3.6, Pandas 3.1.0, Openpyxl 3.1.5, Pytest 9.1.1, HTTPX 0.28.1, Psutil 7.2.2. These are observed local versions, not newly selected production pins. Requirements use broad ranges; pytest is mixed into runtime requirements and no lockfile was found.

Remaining review cases: independent Diwali date accuracy, astronomical accuracy, source timezone, compound festival delimiter, and Tamil/English prose editorial review. Blocked cases: live PostgreSQL fault recovery, external translation-provider timeout, multi-worker shared sessions, and 500,000 simultaneous clients. No fresh performance/load benchmark was run; historical latency results must not be represented as current production capacity.

Preserved source identities (also checked before/after by the HTTP runner):

- SQLite SHA-256: `0974e3ff058360c345299ea6bb869f34c908415c18e1c39e557ad5c8f1f3d6c6`.
- Workbook SHA-256: `79af61509ca85efc68ff8d5660611884e674a4a257aecf3d95d6520ef2021ef9`.

## Security and scalability findings

| Priority | Finding and evidence | Consequence / proposed treatment |
|---|---|---|
| Critical before private documents | No identity provider, JWT validation, roles, tenant ownership or document ACLs | Establish backend authorization and tenant-scoped access before ingestion/retrieval |
| High | Process-local session and limiter dictionaries | Workers lose/diverge context and multiply limits; add tested Redis adapters and outage semantics |
| High | PostgreSQL only compiled, not integration-tested | Validate migrations/import/reconciliation, constraints, locks, rollback, reads and concurrency on a disposable real server |
| High | No document ingestion, retrieval, evidence validator or inference boundary | Build isolated knowledge branch; deterministic structured facts must never be overwritten by generation |
| High | DEBUG logs include original and normalized questions; exception logging can include SQL parameters | Define redaction, safe exception logging and restricted log access before handling private content |
| High | APP_ENV defaults to development; production guards use exact comparisons | Add validated environment settings and reject unsafe production configuration |
| Medium | Runtime DB credential can also be used for administrative writes | Separate importer/migration and read-only serving roles; keep workbook operations administrative |
| Medium | No Docker, CI, readiness/liveness routes, metrics/tracing or recovery drills | Add repeatable builds, automated gates, dependency health and operational runbooks |
| Medium | Security headers exist, but no CSP/host policy or explicit proxy/CORS deployment contract | Define actual gateway/origin/host/TLS trust settings and verify all error responses |
| Medium | Local-only performance evidence; source-window reconciliation adds work | Benchmark real PostgreSQL/concurrency before changing pools, caching or scaling |
| Medium | Finite date/phrase grammar, fixed workbook coverage and untranslated prose | Preserve explicit no-answer behavior; introduce reviewed vocabulary and measured multilingual evaluation |
| Medium | Broad dependency ranges, no reproducible lock/build, no configured static analysis | Capture reproducible tested dependencies and add incremental checks |
| Low | Historical docs contain setup-era wording and references not matching current structure | Update operational docs with each approved phase; treat source/tests as current truth |

Existing safeguards worth retaining: parameterized reads, strict validation, body cap, rate limit, opaque cookies, safe text rendering, generic client errors, source attribution, immutable migration schema, full reconciliation, explicit missing-data behavior, and frozen regression fixtures. No penetration test, dependency vulnerability scan, or secret audit was performed; pip check only checks dependency consistency.

Docker executable is present; a read-only engine probe failed with access denied to Docker configuration and the engine pipe. This does not establish that Docker is unavailable. No psql or redis-server executable was found on PATH. No services, models, packages or cloud resources were provisioned during Phase 0.

## Proposed migration plan and complexity

These are implementation work packages and engineering effort estimates, not vendor compatibility endorsements or calendar commitments. One experienced engineer, access to test infrastructure and timely review are assumed. Dependencies, source editorial work, security review and hardware benchmarking can extend elapsed time. No new versions/providers were selected in this audit.

| Phase | Scope and completion gate | Complexity / indicative effort |
|---|---|---|
| 0 | Audit, fresh baseline, reviewed documentation and separate commit | Completed audit work in this change |
| 1 | Real PostgreSQL integration environment; validate existing migrations, queries, provenance, rollback and concurrency; preserve SQLite | Medium, 3–5 engineer-days |
| 2 | Session interface plus Redis adapter, safe versioned serialization, TTL and cross-worker locking/failure tests | Medium-high, 3–5 days |
| 3 | Validated identity/JWKS integration, RBAC/tenant context, shared limits, redacted logging and isolation tests | High, 5–10 days |
| 4 | Modular AI provider/orchestrator/classifier/validator; structured branch remains authoritative and existing response contract passes | High, 4–7 days |
| 5 | Versioned PDF/article ingestion, validation, local/S3 adapters, metadata/ACLs, durable jobs, deletion/reindexing and failure tests | High, 7–12 days |
| 6 | Qdrant candidate adapter, embeddings, lexical/semantic fusion, reranking, filters, citations, confidence/no-answer evaluation | High, 7–12 days |
| 7 | vLLM-compatible provider, candidate Qwen model, bounded inference and measured Tamil/Tanglish/English quality/capacity | High, 5–10 days plus hardware access |
| 8 | Additive citation/source UI and error/loading integration without redesign or unsafe HTML | Medium, 2–4 days |
| 9 | Independent retrieval/faithfulness/citation/isolation evaluation, failure injection and measured load tests | High, 5–10 days |
| 10 | Docker/deployment configuration, health/metrics, recovery/security runbooks and priced AWS options | High, 4–7 days |

Indicative remaining implementation effort: 45–82 engineer-days, with evaluation work throughout. The requested commit sequence includes an extra multilingual-answer-validation commit; place it after provider integration and before the evaluation commit, with its own tested scope. Each phase ends with regression/integration checks, diff review and a focused commit. Unresolved critical failures block progression.

Recommended design decisions for later approval:

1. Keep calendar SQL and RAG knowledge routing inside one modular FastAPI service. Ambiguous calendar requests must clarify, never fall through to a model that invents structured facts.
2. Introduce narrow state/model/storage/vector/job interfaces with local adapters. Add dependencies only when their phase requires them, pin tested builds and use explicit timeouts and bounded work.
3. Bind private conversation state to authenticated identity/tenant. Apply tenant/ACL filters before both keyword and vector retrieval, reranking, context construction and citation/document download. Cache keys must include authorization scope and document version.
4. Store document/version/job metadata in new additive tables. Use idempotent ingestion, content hashes, bounded extraction, durable queue/retry state, and coordinated vector deletion/reindexing. Treat retrieved text as untrusted evidence, not instructions.
5. Define answerability and source-support checks before model activation. An LLM self-rating is not sufficient evidence. Fail closed when retrieval or authorization fails, and keep source citations auditable.
6. Budget model calls and retrieval work independently of request counts. Preserve deterministic availability when optional AI dependencies fail; define whether Redis/identity failures must deny affected requests.

## Potential breaking changes and mitigations

- Authentication changes anonymous access and frontend request handling. Decide public calendar access separately from private knowledge/admin routes; test migration behavior explicitly.
- Redis serialization must round-trip date objects, pending/last-query slots, festival tuples and timing filters. Distributed locks need ownership-safe release and bounded lease behavior to avoid lost updates. Do not use pickle.
- SQL dialect differences, JSON comparison, generated IDs and lock behavior can surface only on PostgreSQL. Existing explicit source/day IDs also warrant sequence-state validation before any future insertion workflow.
- New migrations must not alter schema_v1 or reset the existing database. More than one completed import is currently rejected by repository startup; future calendar-version support requires a separate approved contract.
- New citations/metadata should be additive response fields with tests; retain existing fields, statuses and deterministic data equivalence. Streaming needs a separate negotiated contract. AI latency can exceed the current 15-second browser timeout.
- Shared limits behind a proxy require deliberate client-IP trust configuration; trusting arbitrary forwarding headers would permit bypass. User/tenant/model quotas need independent definitions.
- RAG explanations and calendar facts can overlap. Define mixed-query composition so SQL facts are preserved and unsupported fields stay unavailable, even when documents assert different values.
- Raw diagnostics currently expose source records to anonymous callers. Private-document diagnostics need redaction and backend access controls before reuse of this UI pattern.

## Risks, dependencies and budget boundary

Required external prerequisites for later phases include a disposable PostgreSQL server, Redis test service, identity-provider issuer/audience/roles and tenant rules, approved PDFs/articles with access policies, embedding/reranker artifacts and license review, Qdrant compatibility testing, and inference hardware or an approved local endpoint. No provider credentials should enter source control. No need to ask for these to complete Phase 0.

The INR 50,000/month target is a design constraint, not a validated estimate. Region, availability, storage, traffic, backup retention and GPU duty cycle are unspecified. Do not assume continuously running GPU inference plus the full managed-service list fits. Obtain current official pricing during deployment planning and benchmark GPU memory/throughput before recommending permanent hosting. No resources or cloud costs are authorized by this audit.

## Git and handoff

The initial `git status --short` returned "not a git repository"; there was no existing history or working-tree diff to review. Initialize local Git to satisfy the explicit commit request and stage only this audit document. Existing source/data/assets remain untouched and untracked or ignored; the audit commit is not a complete source snapshot. Review the staged diff and run `git diff --cached --check` before committing as `docs: document existing architecture and audit`. Fresh test evidence remains at the paths above.

Stop after Phase 0. Do not start PostgreSQL changes or later phases until the owner approves this audit.
