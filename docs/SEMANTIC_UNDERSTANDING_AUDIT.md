# Understanding layer audit

The running loopback app uses the deterministic `ChatService` with memory sessions and read-only SQLite. No live model endpoint, model weights or identity endpoint has been configured. `VLLMProvider` implements real HTTP inference but was wired only to authenticated document evidence selection; `ExtractiveDevelopmentProvider` is a fixture selector, not a language model.

`IntentClassifier` chooses calendar/knowledge/conversation routes using aliases, dates and explanation cues. `ChatService.answer` then builds a set of matching intents. Festival entities add a festival intent even when the requested action is Rasi Palan or Tithi; multiple intents trigger clarification instead of an action-plus-date interpretation. Its normalizer preserves Unicode and dates but does not perform semantic extraction.

`PendingQuery` stores intent, Rasi, date window, festival tuple and missing slots. `last_query` stores the executed search window; this is not necessarily an answer's occurrence date. The in-progress reference correction adds `LastAnswer` for the canonical returned date and entity. Redis stores bounded, validated JSON and binds sessions to identity; no profile-based Rasi preference currently exists. Missing Rasi/date parameters are handled by deterministic templates and preserved pending queries.

`Repository` supplies parameterized calendar, festival and Rasi reads. Festival results are reconciled against imported source cells. Rasi rows are uniquely identified by day and the approved 1–12 Rasi ID; their source cell and original prediction text must be retained. No schema/importer/event-time change is required.

`/api/chat` accepts message/language and returns answer/status/intent/language/data/display/diagnostics/conversation/citations. Security, ownership-scoped sessions, rate limits and the existing response fields must remain. Semantic output will be validated, translated into an allowlisted execution plan and resolved through repository methods; no SQL or authoritative facts may be supplied by a model.

Implementation boundary: reuse the existing vLLM-compatible provider behind an explicit understanding flag. Extract a primary action separately from festival/date/Rasi entities, validate with Pydantic, resolve references deterministically, and execute existing read services. Malformed/low-confidence/model-failure cases may use only conservative, unambiguous deterministic paths. Live model quality and production sign-off remain pending a real configured endpoint.
