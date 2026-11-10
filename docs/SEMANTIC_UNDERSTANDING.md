# Semantic understanding and deterministic execution

The implementation separates a proposed meaning from authoritative calendar facts. The [audit](SEMANTIC_UNDERSTANDING_AUDIT.md) records the previous failure points. No real LLM is connected to the current loopback app; no real-model quality or production readiness is claimed.

## Request flow

1. The existing API authenticates, rate-limits and opens an identity-bound session.
2. When configured, `SemanticUnderstanding` calls the existing vLLM-compatible provider. The system prompt asks for one structured action, secondary actions, entities, date reference, language, follow-up status, missing parameters and confidence. User text and bounded session context are data. No document contents, SQL credentials or unrestricted tools are supplied.
3. Pydantic rejects extra fields, unknown actions, invalid types and malformed JSON. Low confidence (below 0.8) and multiple primary actions require a conservative fallback or clarification. This fixed policy awaits real-model calibration; it is not measured classifier accuracy.
4. `ContextResolver` validates named entities and explicit dates, resolves festival occurrences through `Repository.search_festivals` and source reconciliation, and builds an allowlisted execution plan. A model's `resolved_date` candidate is never executed. Unknown, missing or ambiguous festival occurrences ask for clarification. Unsupported astronomy and named-Nakshatra filtering do not fabricate a search result.
5. `ChatService` executes the primary action against existing SQL reads and templates. A festival is a date modifier for Rasi Palan/Tithi/etc., rather than an automatic competing intent. Missing Rasi produces one localized question while retaining the resolved date. The model never supplies predictions or source-backed timing values.
6. A successful answer stores its actual canonical date, answer type, festival entity and source-cell IDs. A search-window boundary is never treated as the returned occurrence. Finite weekday/countdown follow-ups use Python dates and repository records; details show source calendar fields and the associated festival, not invented cultural explanations.

## Example and context rules

With the existing data and a 10 November 2026 clock, `Pongal aniku enna rasipalan for me` resolves to Rasi Palan on 15 January 2027. If no Rasi is provided, the Tanglish response is `PONGAL (2027-01-15) — Entha rasi? Oru rasi kurippidungal.` A subsequent `Mesham` reads the source-backed Mesham prediction for that same date.

Explicit dates override inherited dates. A new named festival starts its own search. A bare entity correcting a generic dated festival filter retains that filter, preserving the original calendar corpus. `that day` uses the last canonical answer, including historical dates; an entity echoed by a model from context does not trigger a new upcoming search. `next year` after a festival uses the canonical answer year plus one and looks up that festival again; it asks for clarification if the requested year is outside the preserved 2025–2027 coverage. Personal Rasi requests with no date use today in the configured calendar timezone, but never assume a Rasi.

Pending slots, last executed queries and last answers have distinct purposes. Current-date independent questions do not borrow an unrelated festival date. Reset is handled without calling the model. Knowledge turns clear the prior calendar answer reference. Multi-date answers have no single implicit date; the bot asks which date is intended.

## Configuration

Use environment variables; the app does not automatically load `.env` files:

```powershell
$env:UNDERSTANDING_ENABLED = 'true'
$env:LLM_BACKEND = 'vllm'
$env:LLM_URL = 'http://127.0.0.1:8001/v1' # only after a real server exists
$env:LLM_MODEL = 'YOUR_SERVED_MODEL_NAME'
# Supply LLM_API_KEY through your environment/secret manager if required.
```

`UNDERSTANDING_ENABLED` is independent of the optional private-document RAG flag. Model name, endpoint and budgets reuse `model_provider.py`; its protocol remains replaceable without changing calendar execution. The adapter uses bounded HTTPX requests, a 3-second connection/20-second request timeout, bounded transient retries, input/output/response budgets and per-process concurrency limits. Invalid structured content is not retried as though it were a transport error. Only model name, latency and usage are logged, not prompts or conversation content. Long inputs can exceed the conservative byte-based budget and trigger safe fallback; exact tokenizer limits and capacity require live benchmarking.

Startup refuses disabled or extractive fixture providers for understanding. Endpoint URLs cannot contain embedded credentials or fragments; production requires HTTPS unless private HTTP is explicitly authorized. This does not prove that an endpoint is reachable or a model is good. Core readiness does not certify semantic inference quality. Use the existing production identity/TLS/network configuration and test actual model issuance, capacity, security and deployment before release.

When understanding is disabled, or when a configured provider fails, a limited deterministic composition fallback supports unambiguous known actions with verified festival/date modifiers and pending slots. Its diagnostics say `deterministic_composition` or `deterministic_fallback`; successful configured-model extraction says `llm_structured`. This fallback expands compound action tokens from the existing alias vocabulary and does not claim general natural-language understanding. Ambiguous actions, unverified personal attributes and unknown entities ask for clarification. Existing simple deterministic calendar routes remain backward compatible.

## Sessions and validation

Redis keeps the existing owner binding, inactivity expiry, locking and stale-worker fencing. The additive optional `last_answer` JSON field validates ISO dates, a bounded answer type, a canonical festival tuple and at most 50 source-cell IDs. New readers accept old version-1 payloads without that field; no context date is guessed for those sessions. Old binaries strictly forbid unknown fields, so deploy the upgraded workers together or use a coordinated session-namespace rollout. A mixed old/new binary rollout is not claimed compatible. No new personal profile store is introduced.

`tests/test_semantic_understanding.py` exercises the actual provider adapter with HTTPX fixture responses, structured validation, multilingual action/date combinations, pending slots, missing records, timeouts, unverified entities, explicit-date precedence, historical references, next-year context, private knowledge gates and API lifecycle/session isolation. `tests/test_answer_references.py` covers deterministic references and real Redis transfer across store instances. These fixtures prove contracts and safety boundaries, not Qwen/Tanglish accuracy. See [executed results and changed files](../reports/enterprise/SEMANTIC_UNDERSTANDING_STATUS.md).
