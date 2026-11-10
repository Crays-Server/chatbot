# Reproducible 1,000-case quality suite

This tunes deterministic rules and templates, not a language model. The existing FastAPI/SQLAlchemy application and imported database are reused. No paid translator or API key is introduced.

This page documents the frozen original calendar corpus. Current enterprise regression coverage and local adapter limitations are recorded in the [implementation status](../reports/enterprise/IMPLEMENTATION_STATUS.md). The final corpus replay passed all 990 executable cases; six review and four blocked historical labels remain separate. See [final corpus results](../reports/quality1000/enterprise-final-20261110.md).

## Windows commands

From `D:\chatbot` after importing the database:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-qa.txt
# One repeatable command: starts its own isolated local server and saves a unique report.
.\.venv\Scripts\python.exe -m qa_suite.run
# Optional named run; existing report labels cannot be overwritten.
.\.venv\Scripts\python.exe -m qa_suite.run --label my-run-001
# Reproduce specific failures or a category:
.\.venv\Scripts\python.exe -m qa_suite.run --label focused-001 --category conversation
.\.venv\Scripts\python.exe -m qa_suite.run --label reproduce-001 --ids OMTC-0761 OMTC-0769
# Existing regressions and separate controlled performance measurements:
.\.venv\Scripts\python.exe -m pytest -q --junitxml=reports/quality1000/pytest-regressions.xml
.\.venv\Scripts\python.exe -m qa_suite.performance
```

Functional failures return exit code 1. Review/blocked cases are counted separately and never passed. The corpus runner and pytest counts are separate: pytest does not pretend its supplemental regression count is 1,000 API cases.

## Corpus and oracle

Active corpus: `tests/chatbot/cases/corpus-v2.json`, exactly `OMTC-0001`–`OMTC-1000`. Allocation: language 300; calendar 200; domain 200; conversation 150; integrity/API/security 150. Every case has a focus, category, related semantic group, input/sequence, deterministic clock, expected behavior, language, method and result-report reference. Both generator and pytest reject duplicate executable specifications, excluding superficial ID/focus/category metadata.

`source-fixtures.json` is an independent SQL snapshot with original source cells and approved terminology. Expected records are not obtained from the chatbot or its repository. Original workbook/database hashes are checked before and after execution. Drift stops a run; the generator refuses silently replacing fixtures from a changed database. New data needs deliberate fixture review and corpus versioning.

HTTP cases run the actual app factory and `/api/chat` on Uvicorn, using a read-only snapshot. Request-local clocks are injected only in `qa_suite/server.py`, not production routes. Component/fault checks use actual classes, disposable database copies and explicit mock failures. No destructive statement runs on imported data. Responses are checked for exact records, every turn's response language, approved Tamil terms, preserved timing strings, localized labels and independently parsed source transitions. Results retain each conversation step and elapsed time; failures have stable IDs and reproduction commands.

## Baseline integrity

No Git repository was present. `reports/quality1000/backup-before-fixes` contains the original files and SHA-256 manifest. `baseline-verified.json` was executed before application changes. The initial language-expectation audit and later correction of 18 overlapping native/mixed-language cases are documented in `corpus-audit.md`; historical artifacts remain archived.

The final distinct v2 corpus was run against the untouched backup (`baseline-distinct.json`) and fixed application (`final-distinct.json`) with identical final assertions and corpus hashes. Thus the comparable baseline does not rewrite historical results.

```powershell
# Replay the unchanged pre-fix application with the current harness:
$env:OMTC_QA_APPLICATION_ROOT = 'D:\chatbot\reports\quality1000\backup-before-fixes'
.\.venv\Scripts\python.exe -m qa_suite.run --label baseline-replay-new
Remove-Item Env:\OMTC_QA_APPLICATION_ROOT
```

This override affects only QA imports. Do not set it when starting the user-facing app.

## Verified application fixes

Completed context is retained separately from pending clarifications. Year/date/Rasi/festival-name refinements and language-only changes requery the resolved intent. Explicit intent changes may reuse the date without borrowing unrelated entities. `reset conversation`, `start over`, `புதிய உரையாடல்` and `pudhusa aarambi` clear both contexts and preferred language. Next-week ranges ask for dates; explicit this-month refinements use the festival intent. Pending slots still clear after execution. Default development sessions remain in memory; configured [Redis sessions](REDIS_SESSIONS.md) preserve isolation/expiry and share state across workers.

Timing qualifiers filter source records: Gowri-only, morning Nalla, and evening Gowri queries no longer return unrelated timings. General Nalla Neram requests keep the existing four-field response. No source timing is changed.

API safeguards reject nonprinting-only input, cap chat bodies at 8,192 bytes (including chunked input), and enforce a bounded per-client-IP fixed window. Document uploads have their own bounded size validation. Default: 120 requests per 60 seconds. `CHAT_RATE_LIMIT=0` explicitly disables throttling for a controlled environment. Forwarded IP headers are not trusted. Rate rejection returns 429 with `Retry-After`; oversized requests return 413. Default development rate state is per worker; `RATE_LIMIT_BACKEND=redis` shares atomic counters across workers. Functional QA disables throttling explicitly; independent cases verify both limiters.

Backend/translation failures are logged and return structured HTTP 503, not success or leaked exceptions. Conflicting verified translations are rejected rather than choosing an arbitrary entry. Source prose is unchanged.

## Measured scope and remaining gaps

See `reports/quality1000/REPORT.md` for actual counts, review/blocked IDs, language/category results, changed files and measurements. The separate workload is 200 sequential plus 424 HTTP requests with eight concurrent clients, and 200 direct SQLite reads. Development targets: p95 <=250 ms sequential, <=1,000 ms with eight clients, zero failures. CPU/RSS measurements cover the test-server process tree. No PostgreSQL capacity, 500,000-request workload or massive concurrency is claimed.

Six source/editorial cases require review; four require unavailable infrastructure/providers or exceed this workload. They are not passes. Diwali 2026 is tested for imported-date fidelity, while independent calendar accuracy remains review-only. Fasting/inauspicious-time gaps and untranslated prediction prose remain explicit. No astronomical data or unapproved translation service is generated.
