# Semantic understanding and answer-reference implementation

## Root cause and delivered behavior

The old calendar service collected matching intent aliases into one set and added a festival entity as another intent. It could not express a primary Rasi Palan/Tithi action with a festival as its date modifier. Separately, successful festival searches stored their search window in `last_query`; the returned occurrence was not stored as an answer reference. These were distinct failures.

The implementation adds a validated semantic proposal, an authoritative execution plan and a canonical last-answer record. The model proposes an action and linguistic entities; it never supplies executed dates, predictions, SQL, tools or timing values. Festival lookups use existing repository methods and source reconciliation. Missing Rasi retains the resolved festival date and asks one localized question. Subsequent Rasi replies execute the same dated query. New named festivals search independently; explicit dates win; historical references and pending entities keep their canonical dates. Weekday and day differences use Python dates and verified calendar records. Knowledge explanations remain behind the existing tenant/ACL-controlled RAG layer.

The critical local example now returns `rasi_palan`, date `2027-01-15`, Tanglish and missing `rasi`, with no generic festival rows or invented horoscope. `Mesham` then reads the existing prediction for that date. `When next Diwali?` followed by `Which weekday is that?` returns `Thursday, 2027-10-28.`

## Actual provider and release boundary

The supported configured inference adapter is the existing HTTPX-based `VLLMProvider`, selected with `LLM_BACKEND=vllm`, `LLM_URL`, `LLM_MODEL` and `UNDERSTANDING_ENABLED=true`. The model is replaceable through configuration and the provider protocol. No actual provider endpoint or model is connected to the current app. No real LLM calls were tested, no weights were downloaded and no GPU/cloud resources were provisioned. The local API runs the limited, labelled deterministic composition fallback. It is not general semantic understanding.

Provider-contract tests use explicit HTTPX model fixtures, including API lifecycle integration. They test validation, routing and authority, not linguistic quality. Real Tamil/Tanglish semantic accuracy, model availability, latency/concurrency, hosted identity, regional deployment/security and production acceptance remain pending. Production configuration is prepared with guards; production readiness is **not verified**. Multi-action requests and unsupported named-Nakshatra/astronomy searches ask for clarification or report unavailable rather than inventing capabilities. Cultural explanations require authenticated supporting RAG evidence.

Redis/session ownership, TTL and stale-worker fencing are preserved. Optional version-1 answer context reads older payloads, but old workers cannot read the new field; coordinate worker upgrades/session namespaces. No user profile or inferred personal Rasi store is introduced.

## Executed validation

Final full suite: **299 passed, zero failures/errors/skips**, in 233.49 seconds, with disposable real PostgreSQL, authenticated Redis and API-key-protected Qdrant. Evidence: `semantic-regressions.xml`. All 152 original regressions remain; the run includes 11 real PostgreSQL integration cases, existing security/ACL/failure checks and all new semantic/reference tests. One existing Starlette/httpx deprecation warning remains.

`semantic-components.xml` records 63 focused passes and one live-Redis skip in that isolated run; the complete 299-case run enabled Redis and executed that case with zero skips. The frozen corpus replay passed **990 executable cases**, with six review and four blocked labels kept separate. Evidence: `../quality1000/semantic-understanding-verified-20261110.md` and its empty `-failures.json`. Assertions and corpus definitions were not weakened. Local API smoke checks for the critical Tanglish request, Mesham follow-up, Diwali weekday and countdown passed; `semantic-api-smoke.json` explicitly records no real LLM calls. Python syntax compilation, dependency consistency and Git whitespace checks passed.

Original database SHA-256: `0974e3ff058360c345299ea6bb869f34c908415c18e1c39e557ad5c8f1f3d6c6`.

Original workbook SHA-256: `79af61509ca85efc68ff8d5660611884e674a4a257aecf3d95d6520ef2021ef9`.

Neither file, the importer, schema, source provenance nor deterministic event-time engine was modified.

## Exact source/configuration/documentation files

Created:

- `calendar_chat/followups.py`
- `calendar_chat/ai/schemas.py`
- `calendar_chat/ai/entity_extractor.py`
- `calendar_chat/ai/context_resolver.py`
- `calendar_chat/ai/deterministic_understanding.py`
- `calendar_chat/ai/query_normalizer.py`
- `tests/test_answer_references.py`
- `tests/test_semantic_understanding.py`
- `docs/SEMANTIC_UNDERSTANDING_AUDIT.md`
- `docs/SEMANTIC_UNDERSTANDING.md`

Modified:

- `.env.production.example`
- `README.md`
- `calendar_chat/api.py`
- `calendar_chat/conversation.py`
- `calendar_chat/sessions.py`
- `calendar_chat/service.py`
- `calendar_chat/ai/orchestrator.py`
- `calendar_chat/ai/intent_classifier.py`
- `calendar_chat/ai/prompt_manager.py`
- `docs/ENTERPRISE_ARCHITECTURE.md`
- `docs/AI_EVALUATION.md`
- `docs/REDIS_SESSIONS.md`

New committed evidence consists of this report, `semantic-components.xml`, `semantic-regressions.xml`, `semantic-api-smoke.json`, and the verified corpus summary/empty failure list named above. Full per-case JSON and intermediate run diagnostics are retained locally in `reports/quality1000/`; they are generated artifacts, not source changes. Earlier 216-test phase evidence remains unchanged.
