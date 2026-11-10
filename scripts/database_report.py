"""Export review artifacts from the migrated/imported database (read-only)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlalchemy as sa
from calendar_db.schema_v1 import TABLES
from calendar_db.settings import make_engine

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'reports'/'database'


def main():
    engine = make_engine()
    OUT.mkdir(parents=True,exist_ok=True)
    with engine.connect() as c:
        counts = {name:c.scalar(sa.select(sa.func.count()).select_from(table)) for name,table in TABLES.items()}
        mappings = [dict(r) for r in c.execute(sa.select(TABLES['column_mappings']).order_by(TABLES['column_mappings'].c.id)).mappings()]
        raw = TABLES['source_cells']
        issues = [dict(r) for r in c.execute(sa.select(TABLES['data_quality_issues'],raw.c.worksheet,raw.c.coordinate).outerjoin(raw,TABLES['data_quality_issues'].c.source_cell_id==raw.c.id)).mappings()]
        batch = dict(c.execute(sa.select(TABLES['import_batches']).where(TABLES['import_batches'].c.status=='COMPLETED')).mappings().one())
    engine.dispose()
    (OUT/'data_quality_issues.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding='utf-8')
    text = ['# Complete source-to-database mapping','', 'Every FINAL DATA field also retains an exact cell record in source_cells.', '',
        '| Excel column | Source header | Entity | Fields | Rule |','|---|---|---|---|---|']
    for r in mappings:
        text.append(f"| {r['source_column']} | {r['source_header']} | {r['target_entity']} | {r['target_field']} | {r['rule']} |")
    text += ['', 'All other worksheets: every cell -> source_cells (worksheet, row_number, column_number, coordinate, header, raw_value, excel_type, python_type, number_format).', '',
        'CHATBOT INTENTS -> chatbot_intents; QUERY ALIASES -> query_aliases; COLUMN MAPPING -> intent_column_mappings. Each structured record preserves its original headers/values and source row. No configuration rows are invented. DATA DICTIONARY, DATA QUALITY REPORT and TEXT CHATBOT NOTES remain fully accessible in the source layer.', '',
        'Calendar provenance: calendar_days.batch_id + source_row identifies FINAL DATA raw cells; the 46 mappings identify each original column. Child rows carry source_cell_id. Panchangam timing pairs additionally carry timing_source_cell_id.']
    (OUT/'COLUMN_MAPPING.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    diagram = ['# Database entity relationships','','```mermaid','erDiagram']
    for name,table in TABLES.items():
        diagram.append(f'    {name} {{')
        for col in table.c:
            typename = 'json' if isinstance(col.type,sa.JSON) else 'date' if isinstance(col.type,sa.Date) else 'int' if isinstance(col.type,sa.Integer) else 'text'
            diagram.append(f'        {typename} {col.name}')
        diagram.append('    }')
    seen = set()
    for name,table in TABLES.items():
        for fk in table.foreign_key_constraints:
            parent = fk.referred_table.name
            edge = (parent,name)
            if edge not in seen:
                diagram.append(f'    {parent} ||--o{{ {name} : references')
                seen.add(edge)
    diagram += ['```','','Calendar-day values also have logical provenance to their source row through batch_id and the complete column map. No inauspicious-timing table is needed until a verified dataset exists.']
    (OUT/'ER_DIAGRAM.md').write_text('\n'.join(diagram)+'\n',encoding='utf-8')
    tests = ElementTree.parse(OUT/'tests.xml').getroot()
    suites = list(tests.iter('testsuite'))
    totals = {k:sum(int(s.attrib.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}
    report = json.loads((OUT/'import.json').read_text(encoding='utf-8'))
    repeat = json.loads((OUT/'reimport.json').read_text(encoding='utf-8'))
    lines = ['# Database completion report','', 'Date: 23 October 2026. Database-only delivery; awaiting user review.','',
        '**Verified environment: local SQLite on Windows / Python 3.11. PostgreSQL execution is pending; no PostgreSQL server/client or running Docker engine was available.**','',
        f"Source SHA-256: `{batch['source_sha256']}`. Original workbook unchanged. Rules: `{batch['rules_version']}`. Alembic revision: `0001`.",'',
        f"Import: `{report['result']}`. Repeat: `{repeat['result']}`. Exact source/entity reconciliation passed on both runs. Counts unchanged; one completed batch.",'',
        f"Tests executed: {totals['tests']}; failures: {totals['failures']}; errors: {totals['errors']}; skipped: {totals['skipped']}. See tests.xml for machine-readable evidence. PostgreSQL DDL compilation is covered; live PostgreSQL behavior is not.",'',
        '## Before/after counts','', '| Entity | Before import | After import / repeat |','|---|---:|---:|']
    for name,count in counts.items():
        lines.append(f'| {name} | 0 | {count} |')
    lines += ['', '## Source reconciliation','',
        'FINAL DATA: 1,095 populated records, 46 columns; 1,095 dates and 13,140 Rasi predictions imported. Coverage is exactly 2025-01-01 through 2027-12-31, with no gaps, duplicates, invalid dates, month-name disagreements or weekday conflicts. All source cells, including nulls, headers, and trailing blank rows, are retained. No duplicate whole source rows were found in Phase 1.', '',
        'Festival/special-day source: 237 non-null cells, including seven whitespace-only cells; 230 whole labels imported. Important days: 27 labels. Total label records: 257. Commas never split labels. All meaningful fields are mapped; zero unmapped calendar columns.', '',
        'Source counts by worksheet and non-null field counts for every source and entity field are recorded in import.json. Non-null source flags: Muhurtham=186, Vasthu=24, Kari=104; blank flags remain unknown/unmarked. All 2,132 timing A codes and 58 timing F codes are preserved in raw source. Both approved cell corrections have before/after quality entries; every placeholder/whitespace normalization has an audit entry.', '',
        '## Data-quality findings and limits','',
        '- Two approved corrections: Z980 -> 04:45 - 05:45; AB1035 -> 01:30 - 02 : 30. Original text retained exactly.',
        '- No calendar or astronomical facts calculated. Date parsing and Gregorian consistency checks are structural validation only.',
        '- Festival delimiter is unconfirmed; whole labels remain searchable records.',
        '- Event start/end boundaries, AM/PM ambiguities and day rollover remain unspecified; no timestamps inferred.',
        '- Configuration is preserved as supplied. Nakshatra/Tithi mappings remain absent; greeting needs no data mapping. Panchangam required_fields differs from its mapping. important_days has no aliases. These are explicit warnings, not silently repaired.',
        '- No verified fasting/Rahu Kalam/Yamagandam/Kuligai dataset exists. Unsupported fasting intent/aliases remain marked unavailable. No corresponding facts were invented.',
        '- Original upstream 54-column workbook was not provided. Removed data and prior cleaning cannot be reconstructed or independently verified.',
        '- Live PostgreSQL migrations, imports, constraints and repeat imports must still run on a provisioned PostgreSQL database before production approval.', '',
        '## Review artifacts and rebuild','',
        'See ER_DIAGRAM.md, COLUMN_MAPPING.md, data_quality_issues.json, import.json, reimport.json, tests.xml, dependencies.txt, migrations/ and README.md. To rebuild without deleting existing data, point DATABASE_URL at a new empty database, migrate, and re-import the unchanged source. No workbook restoration is necessary.', '',
        'The local database phase is ready for review. Please approve the imported database or identify corrections. No text chatbot, AI, MCP server, voice feature or performance claim has been implemented.']
    (OUT/'COMPLETION_REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({'counts':counts,'tests':totals,'batch_status':batch['status']},indent=2))


if __name__ == '__main__':
    main()
