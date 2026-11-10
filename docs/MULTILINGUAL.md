# Tamil, Tanglish and English text chat

This guide describes the preserved deterministic calendar engine. The optional hybrid/private-document upgrade is documented in [current architecture](ENTERPRISE_ARCHITECTURE.md), [frontend/auth integration](FRONTEND_AND_AUTH.md), and [deployment readiness](AWS_DEPLOYMENT.md). Historical provider/session limitations below describe the original delivery; the implementation-status report distinguishes current local validation from pending production acceptance.

Current QA update: completed query context is now retained separately from pending slots, so language-only and date/year/Rasi/festival-name follow-ups refine the last answer. `reset conversation` clears both. The API also applies request-size/rate limits. See [the 1,000-case quality-suite guide](QUALITY_SUITE.md) and [actual results](../reports/quality1000/REPORT.md) for the current behavior; earlier implementation reports are historical.

The inspected workspace contains Python, SQLAlchemy and the imported `calendar.local.db`; there is no existing Node.js/PHP/MongoDB app, authentication layer, chatbot endpoint or frontend to extend. This implementation uses that actual stack. It adds `POST /api/chat` and a small same-origin chat page. Original schema, migrations, importer, Excel workbook and imported configuration are unchanged. No migration or data backfill is required.

## Windows commands

Run PowerShell in `D:\chatbot`:

```powershell
# If the project environment does not exist yet:
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:APP_ENV = 'development'
$env:DATABASE_URL = 'sqlite:///calendar.local.db'

# Only needed when preparing an empty local database:
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m calendar_db CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx --report reports/database/import.json

# Start the application:
.\.venv\Scripts\python.exe -m uvicorn calendar_chat.api:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` for chat or `/docs` for OpenAPI. The language selector has Auto, Tamil, Tanglish and English. Responses and diagnostics use text nodes rather than HTML injection; queries and source records render with UTF-8. API calls have a 15-second browser timeout.

Pending clarifications now retain intent, Rasi, resolved date, missing slots and preferred response language in a session identified by an opaque HttpOnly/SameSite cookie. `kadagam` and then `today` complete a pending Rasi query. Success/no-results/unavailable clears the pending query; preferred language remains until explicitly changed or the session expires. A new explicit intent replaces the old pending query. The browser sends its same-origin cookie automatically; requests without a cookie create independent sessions. The store is bounded to 1,000 sessions, expires after 30 idle minutes, and serializes requests per session. State is held in this application instance's memory: restart loses it. Use a single worker for this delivery; multiple workers/replicas require a shared store or sticky routing. This is documented rather than claiming distributed session support.

In another PowerShell window, run:

```powershell
$env:APP_ENV = 'development'
$env:DATABASE_URL = 'sqlite:///calendar.local.db'
.\.venv\Scripts\python.exe -m pytest -q --junitxml=reports/multilingual/tests.xml
.\.venv\Scripts\python.exe scripts/multilingual_report.py
.\.venv\Scripts\python.exe -m pip check
# Optional live HTTP smoke check while the application is running:
.\.venv\Scripts\python.exe scripts/smoke_chat_http.py
```

Tests include the original database regressions and new language/API checks. Chat tests require the imported local database and open it with SQLite `mode=ro`; they assert its file hash is unchanged. Database tests use temporary databases. Coverage and examples are generated from actual reads, not sample facts. Read [IMPLEMENTATION_REPORT.md](../reports/multilingual/IMPLEMENTATION_REPORT.md) for executed results.

Production continues to require `APP_ENV=production` and a real `postgresql+psycopg://...` DATABASE_URL from the deployment secret manager. The database setup instructions are in the root README. No live PostgreSQL server was available for verification. The startup command binds localhost; public exposure should use the existing application's authentication/gateway and infrastructure limits. This workspace had no authentication to preserve. No external translation key, secret or paid dependency has been added.

## API contract

```json
{"message":"Inniku enna thithi?","language":"auto"}
```

`language` is `auto`, `ta`, `tanglish` or `en`. `message` must be a nonblank string of 1–1,000 characters. Unknown fields and invalid language values return HTTP 422. Calendar questions return HTTP 200 with `status` such as `ok`, `clarification`, `no_results`, `out_of_range` or `unavailable`. A database read error returns HTTP 503 with a localized generic message and no SQL details.

Response fields:

| Field | Meaning |
|---|---|
| `answer` | Localized response built from queried records |
| `intent` | Matched intent or null when clarification is needed |
| `detected_language` | `ta`, `tanglish`, `en`, or `mixed` |
| `response_language` | Actual selected answer language |
| `original_query` | Exact input, preserved for diagnosis |
| `normalized_query` | Separate NFC/casefold/space/punctuation normalized copy |
| `data` | Original database records, with IDs, source-cell references and unmodified source values |
| `display` | Localized values alongside their originals, translation status and dictionary references |
| `diagnostics` | Untranslated-value list and dictionary version |
| `conversation` | Preferred language and pending intent/Rasi/date/missing-slot summary |

Example PowerShell request (UTF-8 bytes avoid Windows locale ambiguity):

```powershell
$payload = @{ message = 'இன்று என்ன திதி?'; language = 'auto' } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/chat' -Method Post -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($payload))
```

Equivalent real-data examples for `2025-01-01` appear in [examples.json](../reports/multilingual/examples.json), including full records and translations. Relative dates use the current request time in `Asia/Kolkata`, never a hardcoded date. Tests inject a deterministic clock only through test constructors.

## Query and language rules

Normalization preserves Tamil combining marks and exact original input. Phrase matching respects token boundaries, so `hi` cannot match `hiatus` and `fast` cannot match `fastener`. Unicode NFC, casefold, whitespace and punctuation handling operate on a separate copy. Alias sets identify semantic slots instead of globally replacing substrings. Imported DB aliases are loaded once at startup; supplemental spellings and help/unavailable intents live in `calendar_chat/resources/aliases.json`.

Intent definitions, `data_status`, `required_fields`, imported aliases, routing metadata and source column mappings are loaded from the existing database. Unsupported source status returns unavailable rather than a guessed result. Nakshatra and Tithi use their existing required-field definitions despite missing routing rows. New local rules add help and localized explanations for missing Rahu Kalam, Yamagandam, Kuligai, Karana and Paksha data. They do not add calendar facts or change imported intent rows.

Response-language precedence:

1. Explicit request field `language` other than `auto`.
2. One textual instruction such as `Tamil la sollu`, `Tanglish la sollu`, `Answer in English`, or `தமிழில் சொல்`.
3. Tamil script and recognized English/Tanglish marker counts. Script presence alone is not the only signal. Uncertain mixed ties and conflicting textual instructions ask for a language.

Recognized dates: today/tomorrow/yesterday and their configured Tamil/Tanglish variants; ISO `YYYY-MM-DD`; unambiguous `DD/MM/YYYY` or `DD-MM-YYYY`; a named festival's explicit year. `03/04/2026` asks for ISO rather than assuming a locale. One explicit date is required unless a relative expression or pending date is present. Conflicting dates, multiple Rasis or multiple unrelated intents ask for clarification. Month listing supports the current Gregorian month for festival/important-day queries. Broad unspecified dates are not guessed. Dates outside actual database coverage produce an explicit range message.

All existing imported intents have handlers: greeting, daily calendar, Panchangam, Tithi, Nakshatra, festivals, Nalla Neram/Gowri Nalla Neram, Chandrashtamam, Rasi Palan, Yogam, Muhurtham, Vasthu, Kari, important days and unavailable fasting. Search uses parameters, date indexes and bounded results (50 plus a truncation indicator). Named festival search recognizes whole source labels and verified Tamil equivalents. `Next Pradosham` performs a literal substring search within unchanged whole labels and returns the first available date on/after today. It does not derive fasting dates from Tithi.

Named festival queries without an explicit date/year now return the next matching source date on/after today, rather than all three years. Explicit years restrict the query to that year; tomorrow is an exact date lookup. `DIWALI` aliases include Diwali, Deepavali and தீபாவளி. The source's 2026 Diwali date remains **2026-11-08**, with no external correction. Search headings never present the query-window start as an occurrence. Before returning festival occurrences or no-results, the repository reconciles the requested date window against original source cells and verifies the named filter. Missing source dates, an import mismatch, or a faulty result filter produce an unavailable response with a distinct diagnostic code, not an empty-success result. On 2026-10-24 the original festival cell is null and there is correctly no festival row.

The user has now confirmed that Tithi/Nakshatra clocks are end/transition times and that the following event starts at that transition. `data.timing_context` exposes normalized `end_time`, `start_time`, `following_event`, source references and validation status. Strict explicit AM/PM clocks normalize 12 AM to 00:00 and 12 PM to 12:00; ordered clocks crossing midnight advance the date. Missing/invalid/ambiguous clocks stay null and are explained in the selected language. An `A` event can obtain its end from the next date's **first matching named event**; unrelated/later recurring events are never borrowed. Original source clocks and imported rows remain unchanged. These normalized fields are computed for the response, with no database backfill or migration. The workbook does not specify a clock timezone, so normalized timestamps are local/naive (`timezone: null`), not fabricated UTC instants. Relative today/tomorrow still uses Asia/Kolkata.

## Maintaining terminology without editing source data

`calendar_chat/resources/terminology.json` contains three-language labels/templates, exact-value Tamil mappings, publisher references, a version and optional verified description translations. Restart the server after editing resource files. No database migration is required. Update the dictionary version when approved terms change, run tests, and regenerate the coverage report.

Names were cross-checked against primary publisher references: [MyPanchang's multilingual Nakshatra table](https://mypanchang.com/nakshatras.html), [University of Jaffna terminology](https://www.siddha.jfn.ac.lk/wp-content/uploads/2018/01/Maruthuvavum-Sothidamum.pdf), [Tamil Virtual Academy's month-name source](https://tamildigitallibrary.in/assets/docs/uploads/primary_files/book/TVA_BOK_0000188_%E0%AE%87%E0%AE%B0%E0%AE%BE%E0%AE%95%E0%AE%A4%E0%AE%BE%E0%AE%B3%E0%AE%AA%E0%AF%8D_%E0%AE%AA%E0%AE%BF%E0%AE%B0%E0%AE%A4%E0%AF%8D%E0%AE%A4%E0%AE%BE%E0%AE%B0%E0%AE%AE%E0%AF%8D.pdf), [Apsara's Rasi terminology](https://apsaraepublications.com/e-magz/panchaangam_2015.pdf), [Tamilcube's Yogam terminology](https://astrology.tamilcube.com/tamil-panchangam/), and [Drik Panchang's Tamil festival names](https://www.drikpanchang.com/tamil/tamil-calendar.html?lang=ta). These references supply spellings only; their dates/times never enter answers or overwrite workbook facts. Regional spelling variants exist, and native editorial review remains advisable before production publication.

Only exact recognized values are translated. No fuzzy phonetic conversion or mechanical proper-name translation is used. Unknown values remain original and receive `UNTRANSLATED` diagnostics. A compound festival cell is not translated component-by-component; it requires a verified mapping for the whole cell. English and Tanglish templates preserve the source values. Example out-of-dataset phrases such as `Shukla Saptami` remain untranslated unless an exact referenced mapping is added; `Shravana` and `Pournami` have explicit recognized aliases.

To add an approved free-form translation, append an exact record to `description_translations`:

```json
{
  "category": "rasi_palan",
  "original": "EXACT ORIGINAL DATABASE TEXT",
  "language": "ta",
  "text": "APPROVED TAMIL TRANSLATION",
  "status": "verified",
  "source_reference": "EDITORIAL APPROVAL OR VERIFIED TRANSLATION RECORD"
}
```

Draft entries or entries without approval/reference are ignored. No verified description translations are included in the delivered dictionary. Existing Rasi text has 173 distinct Romanized Tamil values; these remain original and visibly marked in Tamil and English answers. There is no configured language model or translation provider. `Terminology.value` is the isolated local translation interface; any future provider requires explicit integration approval and tests, and must never generate calendar facts.

## Preservation and limitations

The chat executes SELECT queries only. It does not re-open Excel during requests or mutate imported rows. Raw values and prediction text remain original. Timing placeholders/actual nulls use existing normalized statuses, both approved correction strings remain intact, and clocks without a valid explicit AM/PM value are never invented. Blank applicability stays unknown/unmarked, not false. Fasting and absent inauspicious timings have localized unavailable responses. See [the bug-fix report](../reports/bugfixes/REPORT.md) for the current transition-time examples, exact changed files and executed regressions; earlier multilingual reports are historical snapshots.

See [translation-coverage.json](../reports/multilingual/translation-coverage.json) for the exact untranslated values. This is a deterministic rule system, not unrestricted language understanding; uncertain or unknown questions ask for clarification. There is no voice, AI provider, MCP server, new calendar calculation or measured high-concurrency performance result.
