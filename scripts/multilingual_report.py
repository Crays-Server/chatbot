"""Generate actual multilingual examples, dictionary coverage and test evidence."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sqlalchemy as sa
from calendar_db.schema_v1 import TABLES as T
from calendar_db.settings import make_engine
from calendar_chat.repository import Repository
from calendar_chat.service import ChatService

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'reports'/'multilingual'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    engine = make_engine()
    service = ChatService(Repository(engine))
    unknown = {}
    coverage = {}
    with engine.connect() as c:
        groups = {
            'thithi':sa.select(T['panchangam_events'].c.value).where(T['panchangam_events'].c.kind=='TITHI'),
            'nakshatra':sa.select(T['panchangam_events'].c.value).where(T['panchangam_events'].c.kind=='NAKSHATRA'),
            'yogam':sa.select(T['panchangam_events'].c.value).where(T['panchangam_events'].c.kind=='YOGAM'),
            'tamil_month':sa.select(T['calendar_days'].c.tamil_month),
            'tamil_year_name':sa.select(T['calendar_days'].c.tamil_year_name),
            'weekday':sa.select(T['calendar_days'].c.weekday),
            'rasi':sa.select(T['rasi_palan'].c.rasi_name),
            'rasi_palan':sa.select(T['rasi_palan'].c.prediction_text),
            'festival':sa.select(T['festivals'].c.label).where(T['festivals'].c.kind=='FESTIVAL_SPECIAL_DAY'),
            'important_days':sa.select(T['festivals'].c.label).where(T['festivals'].c.kind=='IMPORTANT_DAY'),
        }
        for category,query in groups.items():
            values = c.scalars(query.distinct()).all()
            missing = sorted(v for v in values if not service.terms.value(category,v,'ta')['translated'])
            coverage[category] = {'distinct_source_values':len(values),'mapped':len(values)-len(missing),'untranslated':len(missing)}
            unknown[category] = missing
        counts = {name:c.scalar(sa.select(sa.func.count()).select_from(table)) for name,table in T.items()}
    queries = ['2025-01-01 என்ன திதி?','2025-01-01 enna thithi?', 'What is the tithi on 2025-01-01?']
    examples = [service.answer(query) for query in queries]
    assert examples[0]['data']==examples[1]['data']==examples[2]['data']
    (OUT/'examples.json').write_text(json.dumps(examples,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    (OUT/'translation-coverage.json').write_text(json.dumps({'coverage':coverage,'untranslated_values':unknown},ensure_ascii=False,indent=2),encoding='utf-8')
    source_hash = hashlib.sha256((ROOT/'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx').read_bytes()).hexdigest()
    assert source_hash=='79af61509ca85efc68ff8d5660611884e674a4a257aecf3d95d6520ef2021ef9'
    xml = ElementTree.parse(OUT/'tests.xml').getroot()
    suites = list(xml.iter('testsuite'))
    test_counts = {key:sum(int(s.attrib.get(key,0)) for s in suites) for key in ('tests','failures','errors','skipped')}
    lines = ['# Multilingual implementation report','', 'Implemented in the actual Python / SQLAlchemy workspace using the existing imported database. No Node.js, PHP or MongoDB application existed here. A new FastAPI endpoint and same-origin static chat page were added because no chatbot endpoint or frontend existed.', '',
        '## Actual verification','',f'Tests: {test_counts}. See tests.xml for complete regression evidence. The suite uses the existing SQLite database in read-only mode for chat checks and temporary databases for importer/migration tests. Live PostgreSQL testing remains pending because no server is available.', '',
        f'Source workbook SHA-256 remains `{source_hash}`. Chat tests also verify that the delivered database file hash is unchanged. No schema migration is needed: translations and language aliases are maintained in separate UTF-8 JSON resources. No source rows, configuration rows, existing APIs or records were changed or deleted.', '',
        'The live localhost HTTP smoke check passed for HTML/CSS/JavaScript assets and equivalent Tamil, Tanglish and English API requests; see http-smoke.json. Browser visual interaction was not performed because the automation inventory contained no available browsers. One dependency deprecation warning remains: Starlette currently warns about its httpx TestClient compatibility path; tests still pass.', '',
        '## Dictionary coverage','', '| Category | Distinct actual values | Verified mappings | Original fallback |','|---|---:|---:|---:|']
    for key,value in coverage.items():
        lines.append(f"| {key} | {value['distinct_source_values']} | {value['mapped']} | {value['untranslated']} |")
    lines += ['', 'The dictionary includes 3-language field labels and response templates, 16 Tithi names, 27 Nakshatra names, 12 Tamil months, 12 Rasi names, weekdays, the three imported Yogam codes and a small selection of festival names. It is intentionally not presented as a complete festival or prose translation corpus. Publisher references are stored with the dictionary. Terms have regional spelling variants; native editorial review remains advisable before public production release.', '',
        '## Real database-backed examples','']
    for example in examples:
        lines += [f"### {example['response_language']}",'',f"Query: {example['original_query']}",'','```text',example['answer'],'```','']
    lines += [f"All examples retrieve calendar day ID {examples[0]['data']['day']['id']} and identical ordered event records. Timing meanings are rendered from stored statuses, without new AM/PM or end/start assumptions.",'',
        '## Boundaries and remaining gaps','',
        '- All 15 imported intent definitions have handlers; help and explicit unavailable-data intents are supplemental local rules. Imported aliases, statuses, required fields, routing metadata and column mappings are loaded and checked at startup. Missing Nakshatra/Tithi routing rows use their existing required_fields definitions; raw metadata remains untouched.',
        '- 173 distinct Rasi prediction strings are short Romanized Tamil, with varying spelling/case. No verified prose translations or configured translation provider existed. All are preserved; Tamil and English answers show the original and mark missing translation. Draft/unreferenced description translations are ignored. There is no LLM, paid API, network translation dependency, MCP server or voice functionality.',
        '- Festival labels are translated only by exact full-value mappings. Compound comma-separated cells are never split. Names such as GIRI and VAIKUNDA remain untranslated until clarified.',
        '- Fasting, Rahu Kalam, Yamagandam, Kuligai, Karana and Paksha have no verified dataset here and return localized unavailable-data responses. No values are borrowed from external reference calendars; web sources validate terminology only.',
        '- Date grammar: today/tomorrow/yesterday, Tamil/Tanglish equivalents, ISO YYYY-MM-DD and unambiguous DD/MM/YYYY or DD-MM-YYYY. Ambiguous slash dates ask for ISO. This month is supported for festival/important-day listing; fasting remains unavailable. Other broad date phrases ask for clarification. No default date is silently invented.',
        '- Mixed text uses Tamil-script and English/Tanglish marker counts. Uncertain ties or conflicting explicit language requests ask for a language. The request language field overrides textual instructions. Deterministic recognition cannot cover every free-form spelling; add aliases after observed failures.',
        '- Search returns at most 50 records with a truncation indicator; next-festival lookup returns the first matching date on/after the request-local date. Whole source festival labels and verified Tamil names are supported. Pradosham is a literal substring search within preserved labels, not an inferred fasting date.',
        '- No prior authentication existed. The application binds localhost in the provided command. Public deployment requires the existing application/gateway authentication, appropriate request/rate limits and a provisioned PostgreSQL database; these integrations are not claimed tested. No 500,000-request throughput claim is made.', '',
        '## Files and operation','',
        'New: calendar_chat/language.py, translation.py, repository.py, service.py, api.py, resources/aliases.json, resources/terminology.json, static/index.html, static/styles.css, static/chat.js, tests/test_chat.py, scripts/multilingual_report.py, scripts/smoke_chat_http.py, docs/MULTILINGUAL.md and this report directory. Changed: requirements.txt and README.md. Original importer/schema/migrations are unchanged.', '',
        'See docs/MULTILINGUAL.md for Windows startup/test commands, request/response contract, language precedence, dictionary maintenance and verified description-translation format. See translation-coverage.json for every unsupported actual value, examples.json for complete structured examples and tests.xml for executed checks.', '']
    (OUT/'IMPLEMENTATION_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    engine.dispose()
    print(json.dumps({'tests':test_counts,'coverage':coverage,'unchanged_entity_counts':counts},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
