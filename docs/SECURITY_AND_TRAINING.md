# Security, logs, and fine-tuning data

The API now emits one structured log line per request with method, path, status, and duration. It does not log message bodies, cookies, or database values. Backend exceptions are logged server-side and returned as generic error responses. Responses include `nosniff`, clickjacking, referrer, and permissions protections; production also adds HSTS. Existing request-size and per-client rate limits remain enabled.

Disposable caches (`.pytest_cache` and Python `__pycache__` directories) may be removed and regenerated. The workbook, SQLite database, migrations, source audit material, reports, and tests are retained because they are provenance or verification artifacts.

Prepare a reviewable training file with:

```powershell
.\.venv\Scripts\python.exe scripts/prepare_finetune.py
```

This writes `artifacts/finetune/calendar_chat.jsonl` plus a SHA-256 manifest. It uses the frozen 1,000-case corpus and produces structured assistant targets from the verified expected records. It does not call an external provider, upload user data, or claim that a model was trained. Provider-specific training requires an explicit provider, model, credentials, privacy approval, and a separate evaluation before deployment.
