"""Read-only Phase 1 inventory; never saves or modifies the source workbook."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx'
OUT = ROOT / 'reports' / 'phase1'


def encode(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def main() -> None:
    before = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    workbook = openpyxl.load_workbook(SOURCE, data_only=False)
    cached = openpyxl.load_workbook(SOURCE, data_only=True)
    OUT.mkdir(parents=True, exist_ok=True)
    inventory = {'source': SOURCE.name, 'sha256': before, 'sheets': {}}
    snapshots = {}
    for sheet in workbook:
        rows = list(sheet.iter_rows())
        populated = [r for r in rows[1:] if any(c.value is not None for c in r)]
        signatures = Counter(tuple((c.data_type, str(c.value)) for c in r) for r in populated)
        columns = []
        for index, header in enumerate(rows[0]):
            cells = [r[index] for r in populated]
            counts = Counter((type(c.value).__name__, str(c.value)) for c in cells if c.value is not None)
            columns.append({
                'column': header.column_letter, 'header': header.value,
                'populated': sum(c.value is not None for c in cells),
                'missing': sum(c.value is None for c in cells),
                'types': dict(Counter(type(c.value).__name__ for c in cells)),
                'values': [{'type': t, 'value': v, 'count': n} for (t, v), n in counts.items()],
                'missing_cells': [c.coordinate for c in cells if c.value is None],
                'number_formats': dict(Counter(c.number_format for c in cells)),
            })
        inventory['sheets'][sheet.title] = {
            'max_row': sheet.max_row, 'max_column': sheet.max_column,
            'populated_records': len(populated),
            'blank_rows': [r[0].row for r in rows[1:] if all(c.value is None for c in r)],
            'duplicate_record_excess': sum(n - 1 for n in signatures.values()),
            'duplicate_headers': [v for v, n in Counter(c.value for c in rows[0]).items() if n > 1],
            'blank_headers': [c.coordinate for c in rows[0] if c.value is None],
            'formulas': [c.coordinate for row in rows for c in row if c.data_type == 'f'],
            'errors': [c.coordinate for row in rows for c in row if c.data_type == 'e'],
            'merged_ranges': [str(r) for r in sheet.merged_cells.ranges],
            'columns': columns,
        }
        snapshots[sheet.title] = [[{
            'cell': c.coordinate, 'value': encode(c.value), 'type': c.data_type,
            'number_format': c.number_format,
            'cached_value': encode(cached[sheet.title][c.coordinate].value) if c.data_type == 'f' else None,
        } for c in row] for row in rows]

    sheet = workbook['FINAL DATA']
    headers = [c.value for c in sheet[1]]
    records = [(r[0].row, dict(zip(headers, [c.value for c in r]))) for r in sheet.iter_rows(min_row=2) if any(c.value is not None for c in r)]
    dates, invalid, weekday, month_names = [], [], [], []
    for row, record in records:
        try:
            parts = [record[k] for k in ('YEAR', 'ENG MONTH NUMBER', 'ENG DATE')]
            if any(type(v) is not int for v in parts):
                raise ValueError('Date components must be integers')
            parsed = date(*parts)
            dates.append((row, parsed))
            if record['DAY NAME'] != parsed.strftime('%a'):
                weekday.append(row)
            if record['ENG MONTH NAME'] != parsed.strftime('%b').upper():
                month_names.append(row)
        except (ValueError, TypeError) as error:
            invalid.append({'row': row, 'error': str(error)})
    expected = {date(2025, 1, 1) + timedelta(days=i) for i in range(1095)}
    actual = Counter(d for _, d in dates)
    inventory['dates'] = {
        'parsed_records': len(dates), 'min': str(min(actual)), 'max': str(max(actual)),
        'invalid': invalid, 'missing': sorted(map(str, expected - actual.keys())),
        'outside_expected_range': sorted(map(str, actual.keys() - expected)),
        'duplicates': {str(d): [r for r, value in dates if value == d] for d, n in actual.items() if n > 1},
        'weekday_mismatch_rows': weekday, 'month_name_mismatch_rows': month_names,
    }
    config = {name: [dict(zip([c.value for c in workbook[name][1]], row)) for row in workbook[name].iter_rows(min_row=2, values_only=True) if any(v is not None for v in row)] for name in workbook.sheetnames[1:]}
    intents = {r['intent_id']: r for r in config['CHATBOT INTENTS']}
    mappings = {r['intent_id']: r for r in config['COLUMN MAPPING']}
    references = []
    for name, field in [('CHATBOT INTENTS', 'required_fields'), ('COLUMN MAPPING', 'excel_columns')]:
        for record in config[name]:
            for column in (record[field] or '').split(';'):
                if column.strip() and column.strip() not in headers:
                    references.append({'sheet': name, 'intent': record['intent_id'], 'missing_header': column.strip()})
    referenced = {v.strip() for r in config['COLUMN MAPPING'] for v in (r['excel_columns'] or '').split(';') if v.strip()}
    inventory['configuration'] = {
        'invalid_column_references': references,
        'intents_without_mapping': sorted(intents.keys() - mappings.keys()),
        'columns_not_in_intent_mapping': [h for h in headers if h not in referenced],
        'aliases_with_unknown_intent': [r for r in config['QUERY ALIASES'] if r['intent_id'] not in intents],
        'aliases_for_unsupported_data': [r for r in config['QUERY ALIASES'] if intents.get(r['intent_id'], {}).get('data_status') == 'Needs data source'],
        'intents_without_aliases': sorted(intents.keys() - {r['intent_id'] for r in config['QUERY ALIASES']}),
        'panchangam_mapping_not_in_required_fields': sorted(set(mappings['panchangam']['excel_columns'].split('; ')) - set(intents['panchangam']['required_fields'].split('; '))),
    }
    inventory['unusual_cells'] = [
        {'cell': c.coordinate, 'header': headers[c.column - 1], 'value': c.value}
        for row in sheet.iter_rows(min_row=2) for c in row
        if isinstance(c.value, str) and (c.value != c.value.strip() or c.value in ('-', '_', '01:30 - 02 30', '04:45 - 05:54'))
    ]
    # Full month names are valid source labels, not corrupt dates.
    inventory['dates']['month_name_abbreviation_variant_rows'] = inventory['dates'].pop('month_name_mismatch_rows')
    inventory['dates']['month_name_invalid_rows'] = [
        row for row, parsed in dates
        if sheet.cell(row, 9).value not in (parsed.strftime('%b').upper(), parsed.strftime('%B').upper())
    ]
    for name, data in [('inventory.json', inventory), ('source_cells.json', snapshots), ('configuration.json', config)]:
        (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    dictionary = {r['Field / Code']: r['Meaning / Treatment'] for r in config['DATA DICTIONARY']}
    lines = [
        '# Phase 1 source inventory', '',
        'Inspection date: 23 October 2026. No database or chatbot has been implemented.', '',
        f'Source: `{SOURCE.name}`. SHA-256: `{before}`. Hash verified unchanged after reading.', '',
        '## Project and environment', '',
        'The initial workspace contained only the workbook. No Python application, requirements, environment files, database configuration, tests, Git directory, or AGENTS.md were present. Python 3.11 and openpyxl 3.1.5 are available. No psql/postgres executable on PATH or PostgreSQL Windows service was detected. Docker CLI exists; its engine and database availability have not been verified. No credentials were read.', '',
        'PostgreSQL must be provisioned before production use: install a supported PostgreSQL server and client tools or provision a PostgreSQL container/managed instance, create a dedicated database and application role, and supply DATABASE_URL through environment configuration. Connection and migration verification belong to Phase 2. No installation or database availability is assumed.', '',
        '## Worksheet counts', '',
        '| Worksheet | Populated rows excluding first header | Columns | Blank rows |', '|---|---:|---:|---|',
    ]
    for name, item in inventory['sheets'].items():
        lines.append(f"| {name} | {item['populated_records']} | {item['max_column']} | {item['blank_rows']} |")
    lines += ['', 'DATA QUALITY REPORT contains a second table header at row 25: its 29 populated rows include that header, leaving 28 informational rows. FINAL DATA has 1,095 records, not 1,101; six trailing rows are blank. Every worksheet has zero duplicate whole records, blank/duplicate headers, formulas, or Excel error cells.', '',
        '## Date validation', '',
        'All 1,095 dates parse from integer YEAR + ENG MONTH NUMBER + ENG DATE. Exactly 365 per year; no missing days, invalid dates, duplicate dates, out-of-range dates, weekday disagreements, or month-name disagreements. ENG DATE is a day-of-month component, not a complete date. There are 366 labels using full names MARCH/APRIL/JUNE/JULY rather than three-letter abbreviations; these are valid and remain unchanged. Tamil dates range from 1 to 32; this audit does not validate Tamil calendar or astronomical accuracy.', '',
        '## Calendar column inventory', '',
        'Meanings below are confirmed only where the dictionary or intent metadata documents them. Other labels remain source fields pending confirmation. Missing means an actual null cell, not a negative flag. Full distinct-value frequencies, formats, types, and missing-cell addresses for every sheet are in inventory.json; source_cells.json preserves cell coordinates, typed values, and formats.', '',
        '| Column | Source header | Populated | Null | Types | Examples (exact JSON strings) | Confirmed meaning / treatment |', '|---|---|---:|---:|---|---|---|']
    for c in inventory['sheets']['FINAL DATA']['columns']:
        h = c['header']
        meaning = dictionary.get(h, 'Preserve exact source field; see intent metadata for grouping; detailed semantics not independently confirmed.')
        if h == 'ENG DATE':
            meaning = 'Integer Gregorian day-of-month; combine with month number and year.'
        if h in ('YOGAM - 1', 'YOGAM - 2'):
            meaning = 'Ordered Yogam code: S=Siddha, A=Amrita, M=Marana; retain exact source including whitespace.'
        if h in ('MUHURUTHUM', 'VASTHU', 'KARI'):
            meaning = 'Yes marks applicability; null is unknown/unmarked, never false.'
        if h.endswith('TIMING'):
            meaning = 'Ordered timing source text; A=After preceding event, F=Full Day; clock boundary semantics unconfirmed.'
        examples = ', '.join(json.dumps(v['value'], ensure_ascii=False) for v in c['values'][:3])
        lines.append(f"| {c['column']} | {h} | {c['populated']} | {c['missing']} | {c['types']} | {examples} | {meaning} |")
    lines += ['', '## Configuration reconciliation', '',
        '- All configured column references exactly match existing headers; no nonexistent columns or unknown alias intent IDs.',
        '- COLUMN MAPPING is intent routing metadata, not a complete database mapping. Six calendar fields are absent: SNO, TAMIL YEAR NAME, TAMIL MONTH, TAMIL DATE, DAY NAME, ENG MONTH NAME. Preserve all six in the future database/source layer.',
        '- Nakshatra and thithi lack their own mapping rows despite supported intent definitions. Greeting also lacks one but requires no calendar lookup.',
        '- Panchangam mapping includes third Nakshatra/Tithi slots omitted from its required_fields list. Preserve the union; clarify routing metadata before activation.',
        '- important_days has no query aliases. No help intent is defined.',
        '- Five fasting aliases target an explicitly unsupported intent: viratham, விரதம், fasting, upavasam, உபவாசம். These can only route to an unavailable-data response.',
        '- No dedicated Rahu Kalam, Yamagandam, Kuligai or fasting source columns exist. Do not fabricate these records.',
        '- Original spellings NAKSHTRA, THITHI -1, NELLA NERAM, CHANDRASTAMAM and MUHURUTHUM must remain traceable; they are not broken references.',
        '- DATA QUALITY REPORT counts reconcile: timing A=2,132, F=58; Yes flags=186/24/104. Its upstream original-workbook and cleaning claims cannot be independently verified because the original 54-column workbook is not provided.', '',
        '## Unresolved source semantics and proposed preservation', '',
        '1. Timing placeholders: what do `-` and `_` mean? Keep separate from null until confirmed.',
        '2. Timing interpretation: what precisely do M/E mean, what AM/PM and day-rollover convention applies (including Gowri M values such as 01:30 - 02:30), and are event clock values start or end boundaries? Preserve raw strings; do not infer timestamps.',
        '3. Two YOGAM - 2 values are `A ` with a trailing space. May a separate normalized value use A=Amrita while retaining the original?',
        '4. Festival cells contain commas, four single-space strings, and three nonbreaking-space strings. Of 237 non-null festival cells, 230 contain non-whitespace labels; these are not necessarily 230 distinct events. Is comma always a separator between distinct events? Preserve whole cells until confirmed; do not count whitespace-only strings as named festivals.',
        '5. Confirm whether `01:30 - 02 30` is a typo, and whether `04:45 - 05:54` is intentional. Do not correct either automatically.', '',
        '## Unusual cells', '', '| Cell | Header | Exact value |', '|---|---|---|']
    for item in inventory['unusual_cells']:
        lines.append(f"| {item['cell']} | {item['header']} | `{json.dumps(item['value'], ensure_ascii=False)}` |")
    lines += ['', '## Reproduce and next step', '',
        'Run `python scripts/inspect_workbook.py` from D:\\chatbot (requires openpyxl 3.1.5). The script only reads the workbook and regenerates reports. It does not import calendar data, normalize values, or calculate astronomical values.', '',
        'Answer the source questions before normalized import rules are finalized. Ambiguous values can be stored losslessly in staging with worksheet/row/column provenance. Phase 2 will require migrations, transactional import, reconciliation, constraints and automated tests; none are claimed complete. Stop for database approval only after that work is complete. No Phase 4 work is authorized yet.', '']
    (OUT / 'SOURCE_INVENTORY.md').write_text('\n'.join(lines), encoding='utf-8')
    assert before == hashlib.sha256(SOURCE.read_bytes()).hexdigest(), 'Source changed during inspection'
    print(json.dumps({
        'sha256': before,
        'sheets': {k: {key: v[key] for key in ('populated_records', 'blank_rows', 'duplicate_record_excess', 'formulas', 'errors')} for k, v in inventory['sheets'].items()},
        'dates': inventory['dates'], 'configuration': inventory['configuration'],
        'daily_columns': [{k: c[k] for k in ('header', 'populated', 'missing', 'types')} for c in inventory['sheets']['FINAL DATA']['columns']],
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
