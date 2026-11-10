"""Reproduce reported A–E cases against actual records and export test evidence."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sqlalchemy as sa
from calendar_db.settings import make_engine
from calendar_db.schema_v1 import TABLES as T
from calendar_chat.repository import Repository
from calendar_chat.service import ChatService
from calendar_chat.conversation import ConversationState

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'reports'/'bugfixes'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    source = ROOT/'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx'
    database = ROOT/'calendar.local.db'
    before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,database)]
    engine = make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    service = ChatService(Repository(engine),clock=lambda:date(2026,10,23))
    state = ConversationState()
    evidence = {
        'reference_date':'2026-10-23 (injected clock for reproducibility, not a production hardcoded date)',
        'A_original':service.answer('kadaagama rasi palan enna iniku',state=state),
        'A_incomplete_followup':[service.answer(q,state=state) for q in ('rasi palan enna','kadagam','today')],
        'B_upcoming':service.answer('when diwali'),
        'B_2025':service.answer('When was Diwali in 2025?'),
        'B_2026':service.answer('When is Diwali in 2026?'),
        'C_tithi':service.answer('Inniku enna thithi?'),
        'C_nakshatra':service.answer('இன்று நட்சத்திரம்'),
        'D_timings_tanglish':service.answer('Inniku nalla neram enna?'),
        'D_timings_tamil':service.answer('இன்று நல்ல நேரம் என்ன?'),
        'E_tomorrow':service.answer('What festival is tomorrow?'),
    }
    with engine.connect() as c:
        d,f,p,r = (T[name] for name in ('calendar_days','festivals','panchangam_events','source_cells'))
        evidence['source_diwali'] = [dict(row) for row in c.execute(sa.select(d.c.date,f.c.label,r.c.coordinate,r.c.raw_value).join(f,f.c.day_id==d.c.id).join(r,r.c.id==f.c.source_cell_id).where(f.c.label=='DIWALI').order_by(d.c.date)).mappings()]
        evidence['source_oct24'] = [dict(row) for row in c.execute(sa.select(d.c.date,r.c.coordinate,r.c.raw_value).join(r,sa.and_(r.c.batch_id==d.c.batch_id,r.c.worksheet=='FINAL DATA',r.c.row_number==d.c.source_row,r.c.header=='FESTIVAL / SPECIAL DAY')).where(d.c.date==date(2026,10,24))).mappings()]
        evidence['source_transition_clocks'] = [dict(row) for row in c.execute(sa.select(d.c.date,p.c.kind,p.c.sequence,p.c.value,p.c.timing_value,p.c.timing_status,p.c.timing_source_cell_id).join(p,p.c.day_id==d.c.id).where(d.c.date.between(date(2026,10,23),date(2026,10,24)),p.c.kind.in_(['TITHI','NAKSHATRA'])).order_by(d.c.date,p.c.kind,p.c.sequence)).mappings()]
    engine.dispose()
    assert before==[hashlib.sha256(p.read_bytes()).hexdigest() for p in (source,database)]
    assert before[0]=='79af61509ca85efc68ff8d5660611884e674a4a257aecf3d95d6520ef2021ef9'
    (OUT/'evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    suites = list(ElementTree.parse(OUT/'tests.xml').getroot().iter('testsuite'))
    totals = {key:sum(int(s.attrib.get(key,0)) for s in suites) for key in ('tests','failures','errors','skipped')}
    lines = ['# Multilingual chatbot bug-fix report','',
        'The current application and actual imported records were inspected. Python/FastAPI/SQLAlchemy, the existing UI, and the imported database are retained. No schema migration or source edit was needed.','',
        f'Executed full suite: {totals}. Machine-readable results: tests.xml. One existing Starlette/httpx TestClient deprecation warning remains; it is not a test failure. Live PostgreSQL and visual browser testing are not claimed.','',
        '## Root causes and fixes','',
        '1. Rasi extraction used exact phrases but lacked the user-supplied Kadagam variants. Added kadaka, kadaga rasi, kadaga and kadaagama to canonical Rasi 4, with user-report authority recorded in the dictionary. The complete original question now executes directly. No fuzzy word replacement or prediction translation is introduced.',
        '2. Each request previously extracted its slots independently, so a date-only follow-up became a daily-calendar query. Session-scoped pending intent/Rasi/date/missing slots now merge only compatible follow-ups. Successful execution clears pending slots. A new explicit intent replaces pending context. Tamil, Tanglish and English slot replies are tested.',
        '3. A single Latin Rasi word defaulted to English because language detection ran afresh. The session now retains preferred response language, with explicit textual/API language changes taking precedence. Missing language clarifications also preserve the original pending query.',
        '4. The formatter rendered A as a vague After phrase and never looked at the next dated continuation. The user subsequently confirmed that explicit Tithi/Nakshatra clocks are end transitions. Strict AM/PM parsing now produces normalized end_time/start_time fields and following-event references without modifying source values. The next date\'s first matching event can provide an A event\'s end. Midnight/noon, chronological midnight rollover, missing/invalid clocks and unrelated next-day events have regressions. Source timezone is unspecified, so no UTC offset is invented.',
        '5. Named festival searches defaulted to the entire workbook date range and the heading displayed the lower bound (2025-01-01) as if it were an occurrence. Inspection did not find a January 1 DIWALI row or a faulty join: January 1 is ENGLISHNEWYEAR. Fixed upcoming/explicit-year selection and removed window dates from search headings. Added explicit Diwali/Deepavali/தீபாவளி aliases. Exact source label matching and independent source/result reconciliation prevent unrelated rows from being shown.',
        '6. Nalla Neram labels were assembled as a generic name followed by a parenthesized period. Four reusable labels now follow the requested Tamil/Tanglish word order. Timing strings remain exact imported values.',
        '7. October 24, 2026 was not a missed import: FINAL DATA!J663 is null. The exact-date query correctly has no festival. Before any no-results response, source cells, imported festival rows, date coverage and filtered results are reconciled. Missing source dates, import mismatches and filter mismatches produce distinct unavailable diagnostics instead of a false no-results response.','',
        '## Confirmed source examples','',
        '- 2026-10-23: Dvadashi until 12:40 PM, followed by Trayodashi. The continuing Trayodashi ends at the next date\'s source clock: 2026-10-24 12:20 PM, followed by Chaturdashi.',
        '- 2026-10-23: Purattathi until 08:08 PM, followed by Uthirattathi. The next date records Uthirattathi until 08:16 PM.',
        '- Imported Diwali dates are 2025-10-20, 2026-11-08 and 2027-10-28. As of the reproducible reference date 2026-10-23, the upcoming query returns 2026-11-08 only. The 2026 source date has not been independently corrected or replaced.',
        '- October 24 source festival cell is null. An empty exact-date result is therefore correct; no festival is fabricated.','',
        '## Exact files created or changed','',
        '- Changed: calendar_chat/resources/aliases.json; calendar_chat/resources/terminology.json; calendar_chat/language.py; calendar_chat/service.py; calendar_chat/repository.py; calendar_chat/api.py; calendar_chat/static/chat.js; docs/MULTILINGUAL.md; README.md.',
        '- Created: calendar_chat/conversation.py; calendar_chat/event_time.py; tests/test_conversation_bugs.py; scripts/bugfix_report.py; scripts/smoke_bugfix_http.py; reports/bugfixes/REPORT.md, evidence.json, tests.xml and live-http.json.',
        '- Existing schema, migrations, importer, original regression test files, original workbook and all imported database rows were preserved.','',
        '## Preservation and remaining limitations','',
        f'Workbook SHA-256: `{before[0]}`. Database SHA-256 before/after this read-only report: `{before[1]}`. Both also have hash-preservation assertions in the chat regression fixtures.','',
        'Conversation sessions are opaque HttpOnly/SameSite cookies with per-session locks, a 30-minute idle TTL and a 1,000-session cap. This delivery uses in-process state: restart loses pending context; use a single worker. Multi-worker/multi-replica deployment requires shared session storage or sticky routing and is not claimed implemented. Sessions are not user authentication.',
        'Normalized end-time fields are response projections; no stored calendar facts were rewritten. Only explicit AM/PM clocks are parsed. Timezone is not supplied by the workbook and remains null. Invalid/missing transitions remain unavailable, especially after the dataset ends. Fasting and missing inauspicious-time datasets remain unsupported. Unverified Rasi prediction text stays original; no prediction or translation is generated.','',
        '## Reproduce','', '```powershell',
        "$env:APP_ENV = 'development'", "$env:DATABASE_URL = 'sqlite:///calendar.local.db'",
        '.\\.venv\\Scripts\\python.exe -m pytest -q --junitxml=reports/bugfixes/tests.xml',
        '.\\.venv\\Scripts\\python.exe scripts/bugfix_report.py',
        '.\\.venv\\Scripts\\python.exe -m uvicorn calendar_chat.api:app --host 127.0.0.1 --port 8000',
        '# In another terminal, with that server running:',
        '.\\.venv\\Scripts\\python.exe scripts/smoke_bugfix_http.py', '```','',
        'The detailed A–E responses, actual source rows and normalized transitions are in evidence.json. The live HTTP check covers cookie-scoped follow-ups and named/year/exact-date queries on the running server.']
    (OUT/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({'tests':totals,'workbook_unchanged':True,'database_unchanged':True,'diwali_source_dates':evidence['source_diwali']},ensure_ascii=False,indent=2,default=str))


if __name__ == '__main__':
    main()
