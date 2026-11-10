"""Transactional, fail-closed workbook import. Never writes an Excel file."""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
import sqlalchemy as sa

from .schema_v1 import TABLES, import_batches as batches

RULES_VERSION = '2026-10-23-v1'
RASIS = ('Mesham', 'Rishabam', 'Mithunam', 'Kadagam', 'Simmam', 'Kanni', 'Thulam', 'Viruchigam', 'Dhanusu', 'Makaram', 'Kumbam', 'Meenam')
DAY_FIELDS = {
    'SNO': 'serial_number', 'ENG DATE': 'english_day', 'ENG MONTH NUMBER': 'english_month_number',
    'YEAR': 'english_year', 'TAMIL YEAR NAME': 'tamil_year_name', 'TAMIL MONTH': 'tamil_month',
    'TAMIL DATE': 'tamil_date', 'DAY NAME': 'weekday', 'ENG MONTH NAME': 'english_month_name',
}
CORRECTIONS = {'Z980': ('04:45 - 05:54', '04:45 - 05:45'), 'AB1035': ('01:30 - 02 30', '01:30 - 02 : 30')}
SHEETS = ('FINAL DATA', 'DATA DICTIONARY', 'DATA QUALITY REPORT', 'CHATBOT INTENTS', 'QUERY ALIASES', 'COLUMN MAPPING', 'TEXT CHATBOT NOTES')


class ImportRejected(ValueError):
    pass


def trim(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def normalize_timing(raw: Any, coordinate: str = '') -> dict:
    value = trim(raw)
    if coordinate in CORRECTIONS:
        original, corrected = CORRECTIONS[coordinate]
        if raw != original:
            raise ImportRejected(f'Correction precondition failed at {coordinate}: source differs from approved original')
        value = corrected
    if value is None or value == '':
        return {'timing_value': None, 'normalized_marker': value, 'status': 'MISSING'}
    if value in ('-', '_'):
        return {'timing_value': None, 'normalized_marker': '-', 'status': 'NO_TIMING'}
    status = {'A': 'AFTER', 'F': 'FULL_DAY'}.get(value, 'RAW_TEXT')
    return {'timing_value': value, 'normalized_marker': value, 'status': status}


def mapping(header: str) -> tuple[str, str, str]:
    if header in DAY_FIELDS:
        return 'calendar_days', DAY_FIELDS[header], 'exact numeric component or separately trimmed text; date uses YEAR/month/day'
    if header in [r.upper() for r in RASIS]:
        return 'rasi_palan', 'prediction_text; normalized_text', 'exact prediction plus separate trim; fixed Rasi order 1..12'
    if header in ('FESTIVAL / SPECIAL DAY', 'IMP DAYS'):
        return 'festivals', 'label', 'whole trimmed label; never split; null/whitespace-only retained only in source_cells'
    if header.startswith(('NAKSHTRA', 'THITHI', 'YOGAM')):
        return 'panchangam_events', 'timing_value; timing_status' if header.endswith('TIMING') else 'value; sequence', 'ordered source slot; timing and Yogam code domains remain separate'
    if 'NELLA NERAM' in header:
        return 'auspicious_timings', 'timing_value; normalized_marker; status', 'M=Morning/E=Evening; approved overrides; placeholders NULL/NO_TIMING'
    if header.startswith('CHANDRASTAMAM') or header in ('MUHURUTHUM', 'VASTHU', 'KARI'):
        return 'daily_observances', 'value; status; sequence', 'source text; Yes=MARKED; blank=UNMARKED (not negative)'
    raise ImportRejected(f'Unaccounted calendar column: {header}')


def load_source(path: Path) -> tuple[Any, str]:
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    # Parse the exact bytes hashed, avoiding path replacement between hashing and parsing.
    from io import BytesIO
    workbook = openpyxl.load_workbook(BytesIO(content), data_only=False)
    if tuple(workbook.sheetnames) != SHEETS:
        raise ImportRejected('Unexpected worksheet structure; inspect source before importing')
    for sheet in workbook:
        for row in sheet:
            for cell in row:
                if cell.data_type in ('f', 'e'):
                    raise ImportRejected(f'Formula/error requires review: {sheet.title}!{cell.coordinate}')
    headers = [c.value for c in workbook['FINAL DATA'][1]]
    if len(headers) != 46 or len(set(headers)) != 46 or None in headers:
        raise ImportRejected('Expected 46 unique nonblank calendar headers')
    for header in headers:
        mapping(header)
    if not set(DAY_FIELDS).issubset(headers) or not {r.upper() for r in RASIS}.issubset(headers):
        raise ImportRejected('Required calendar/Rasi headers missing')
    for coordinate, (original, _) in CORRECTIONS.items():
        if workbook['FINAL DATA'][coordinate].value != original:
            raise ImportRejected(f'Correction precondition failed at {coordinate}')
    return workbook, digest


def source_records(sheet):
    headers = [c.value for c in sheet[1]]
    return [(row[0].row, dict(zip(headers, [c.value for c in row]))) for row in sheet.iter_rows(min_row=2) if any(c.value is not None for c in row)]


def validate_calendar(workbook) -> list[tuple[int, dict, date]]:
    records = []
    for row, values in source_records(workbook['FINAL DATA']):
        try:
            parts = [values[h] for h in ('YEAR', 'ENG MONTH NUMBER', 'ENG DATE')]
            if any(type(p) is not int for p in parts):
                raise ValueError('date components must be integers')
            day = date(*parts)
        except (ValueError, TypeError) as error:
            raise ImportRejected(f'Invalid date at row {row}: {error}') from error
        if values['DAY NAME'] != day.strftime('%a'):
            raise ImportRejected(f'Weekday conflict at row {row}')
        if values['ENG MONTH NAME'] not in (day.strftime('%b').upper(), day.strftime('%B').upper()):
            raise ImportRejected(f'Month-name conflict at row {row}')
        if type(values['SNO']) is not int or type(values['TAMIL DATE']) is not int or not 1 <= values['TAMIL DATE'] <= 32:
            raise ImportRejected(f'Invalid serial/Tamil day at row {row}')
        if any(values[h] is None for h in DAY_FIELDS):
            raise ImportRejected(f'Missing required calendar field at row {row}')
        records.append((row, values, day))
    counts = Counter(d for _, _, d in records)
    if any(n != 1 for n in counts.values()):
        raise ImportRejected('Duplicate/conflicting calendar dates; no arbitrary winner selected')
    expected = {t.date() for t in pd.date_range('2025-01-01', '2027-12-31')}
    if set(counts) != expected:
        raise ImportRejected(f'Coverage mismatch: missing={len(expected-set(counts))}, extra={len(set(counts)-expected)}')
    return records


def project(workbook, batch_id: int) -> dict[str, list[dict]]:
    """Build explicit expected rows, retaining references to exact source cells."""
    records = validate_calendar(workbook)
    result = {name: [] for name in TABLES if name != 'import_batches'}
    ids = {}
    for sheet in workbook:
        headers = [c.value for c in sheet[1]]
        for row in sheet:
            for c in row:
                cell_id = len(result['source_cells']) + 1
                ids[sheet.title, c.coordinate] = cell_id
                value = c.value
                if value is not None and type(value) not in (str, int, float, bool):
                    raise ImportRejected(f'Unsupported raw cell type at {sheet.title}!{c.coordinate}')
                result['source_cells'].append(dict(id=cell_id, batch_id=batch_id, worksheet=sheet.title,
                    row_number=c.row, column_number=c.column, coordinate=c.coordinate,
                    header=headers[c.column-1], raw_value=value, excel_type=c.data_type,
                    python_type=type(value).__name__, number_format=c.number_format))
    sheet = workbook['FINAL DATA']
    columns = {c.value: c.column for c in sheet[1]}

    def cell(row, header):
        return sheet.cell(row, columns[header])

    def ref(row, header):
        return ids['FINAL DATA', cell(row, header).coordinate]

    def issue(code, details, source_cell_id=None, severity='INFO'):
        result['data_quality_issues'].append(dict(batch_id=batch_id, source_cell_id=source_cell_id,
            code=code, severity=severity, details=details))

    for header, column in columns.items():
        entity, field, rule = mapping(header)
        result['column_mappings'].append(dict(batch_id=batch_id, source_column=sheet.cell(1,column).column_letter,
            source_header=header, target_entity=entity, target_field=field, rule=rule))
    for day_id, (row, values, parsed) in enumerate(records, 1):
        result['calendar_days'].append(dict(id=day_id, batch_id=batch_id, source_row=row, date=parsed,
            **{field: trim(values[header]) for header, field in DAY_FIELDS.items()}))
        for kind, names in [('NAKSHATRA', ['NAKSHTRA 1','NAKSHTRA 2','NAKSHTRA 3']),
                            ('TITHI', ['THITHI -1','THITHI - 2','THITHI - 3']),
                            ('YOGAM', ['YOGAM - 1','YOGAM - 2'])]:
            for seq, header in enumerate(names, 1):
                value = trim(values[header])
                timing_header = ('THITHI - 1 TIMING' if header == 'THITHI -1' else header+' TIMING') if kind != 'YOGAM' else None
                if not value:
                    if timing_header and trim(values[timing_header]):
                        raise ImportRejected(f'Timing without event at row {row}, {header}')
                    continue
                if kind == 'YOGAM':
                    if value not in ('S','A','M'):
                        raise ImportRejected(f'Unknown Yogam code at row {row}')
                    value = {'S':'Siddha','A':'Amrita','M':'Marana'}[value]
                timing = normalize_timing(values[timing_header], cell(row,timing_header).coordinate) if timing_header else None
                result['panchangam_events'].append(dict(day_id=day_id, kind=kind, sequence=seq, value=value,
                    source_cell_id=ref(row,header), timing_source_cell_id=ref(row,timing_header) if timing_header else None,
                    timing_value=timing['timing_value'] if timing else None, timing_status=timing['status'] if timing else None))
        for kind, header in [('FESTIVAL_SPECIAL_DAY','FESTIVAL / SPECIAL DAY'), ('IMPORTANT_DAY','IMP DAYS')]:
            label = trim(values[header])
            if label:
                result['festivals'].append(dict(day_id=day_id, kind=kind, label=label, search_key=label.casefold(), source_cell_id=ref(row,header)))
        for rasi_id, rasi_name in enumerate(RASIS, 1):
            header = rasi_name.upper()
            text = values[header]
            if text is not None:
                result['rasi_palan'].append(dict(day_id=day_id, rasi_id=rasi_id, rasi_name=rasi_name,
                    prediction_text=text, normalized_text=trim(text), source_cell_id=ref(row,header)))
        for header in [h for h in columns if 'NELLA NERAM' in h]:
            c = cell(row,header)
            normalized = normalize_timing(c.value, c.coordinate)
            result['auspicious_timings'].append(dict(day_id=day_id, kind='GOWRI_NALLA' if header.startswith('GOWRI') else 'NALLA',
                period='MORNING' if header.endswith('M') else 'EVENING', source_cell_id=ref(row,header), **normalized))
        for header in ('MUHURUTHUM','VASTHU','KARI','CHANDRASTAMAM 1','CHANDRASTAMAM 2'):
            value = trim(values[header])
            if header in ('MUHURUTHUM','VASTHU','KARI'):
                if value not in ('Yes',None,''):
                    raise ImportRejected(f'Unknown applicability flag at row {row}, {header}')
                status = 'MARKED' if value == 'Yes' else 'UNMARKED'
                kind, seq = header, 1
            else:
                status = 'SOURCE_TEXT' if value else 'UNMARKED'
                kind, seq = 'CHANDRASTAMAM', int(header[-1])
            result['daily_observances'].append(dict(day_id=day_id, kind=kind, sequence=seq,
                value=value, status=status, source_cell_id=ref(row,header)))
        for header, column in columns.items():
            c = sheet.cell(row,column)
            if c.coordinate in CORRECTIONS:
                issue('APPROVED_CORRECTION', {'coordinate':c.coordinate, 'original':c.value,
                    'normalized':CORRECTIONS[c.coordinate][1], 'authority':'User confirmed import rules, 2026-10-23'}, ref(row,header))
            if isinstance(c.value, str) and c.value != c.value.strip():
                issue('WHITESPACE_NORMALIZED', {'original':c.value,'trimmed':c.value.strip()}, ref(row,header))
            if c.value in ('-','_') and 'NERAM' in header:
                issue('NO_TIMING_PLACEHOLDER', {'original':c.value,'timing_value':None,'normalized_marker':'-','status':'NO_TIMING'}, ref(row,header))
    for sheet_name, table_name in [('CHATBOT INTENTS','chatbot_intents'), ('QUERY ALIASES','query_aliases'), ('COLUMN MAPPING','intent_column_mappings')]:
        for row, values in source_records(workbook[sheet_name]):
            result[table_name].append(dict(batch_id=batch_id, source_row=row, **values))
    intents = {r['intent_id']:r for r in result['chatbot_intents']}
    mapped = {r['intent_id'] for r in result['intent_column_mappings']}
    for record in result['intent_column_mappings'] + result['chatbot_intents']:
        for header in (record.get('excel_columns') or record.get('required_fields') or '').split(';'):
            if header.strip() and header.strip() not in columns:
                raise ImportRejected(f'Invalid configured column: {header}')
    for alias in result['query_aliases']:
        if alias['intent_id'] not in intents:
            raise ImportRejected(f'Alias references unknown intent: {alias["intent_id"]}')
    for intent_id in sorted(intents.keys()-mapped):
        issue('MISSING_INTENT_MAPPING', {'intent_id':intent_id, 'calendar_lookup_required':intent_id!='greeting'}, severity='WARNING')
    issue('PANCHANGAM_METADATA_DIFFERENCE', {'detail':'Mapping includes third Tithi/Nakshatra slots absent in required_fields; all source slots imported.'}, severity='WARNING')
    issue('UNAVAILABLE_DATA', {'fields':['fasting','Rahu Kalam','Yamagandam','Kuligai'], 'action':'No records fabricated; fasting aliases preserved as unsupported.'}, severity='WARNING')
    issue('NO_IMPORTANT_DAY_ALIASES', {'intent_id':'important_days'}, severity='WARNING')
    issue('TIMING_CONVENTIONS_UNSPECIFIED', {'action':'Raw strings retained; no AM/PM, rollover or boundary inference.'}, severity='WARNING')
    issue('FESTIVAL_DELIMITER_UNCONFIRMED', {'action':'Whole labels preserved; no splitting.'}, severity='WARNING')
    return result


def reconcile(connection, expected: dict[str, list[dict]], batch_id: int) -> dict:
    counts, fields = {}, {}
    for name, wanted in expected.items():
        table = TABLES[name]
        query = sa.select(table)
        if 'batch_id' in table.c:
            query = query.where(table.c.batch_id == batch_id)
        else:
            query = query.where(table.c.day_id.in_(sa.select(TABLES['calendar_days'].c.id).where(TABLES['calendar_days'].c.batch_id == batch_id)))
        if name == 'data_quality_issues':
            query = query.where(table.c.code != 'IMPORT_FAILED')
        actual = [dict(r) for r in connection.execute(query).mappings()]
        def signature(record):
            # Database-generated surrogate IDs are the only non-source values ignored.
            import json
            return json.dumps({k:v for k,v in record.items() if k != 'id' or name in ('source_cells','calendar_days')}, sort_keys=True, default=str, ensure_ascii=False)
        if Counter(map(signature, actual)) != Counter(map(signature, wanted)):
            raise ImportRejected(f'Source/database reconciliation failed for {name}')
        counts[name] = len(actual)
        fields[name] = {c.name:sum(r.get(c.name) is not None for r in actual) for c in table.c if c.name != 'id'}
    return {'entity_counts':counts, 'non_null_counts_by_field':fields, 'reconciled':'all source cells and all projected entity fields match exactly'}


def import_workbook(engine: sa.Engine, path: Path) -> dict:
    workbook, digest = load_source(path)
    # Batch creation is durable even when the data transaction is rejected.
    with engine.begin() as connection:
        if engine.dialect.name == 'postgresql':
            connection.execute(sa.text('LOCK TABLE import_batches IN EXCLUSIVE MODE'))
        existing = connection.execute(sa.select(batches).where(batches.c.source_sha256==digest, batches.c.rules_version==RULES_VERSION)).mappings().first()
        if existing and existing['status'] == 'COMPLETED':
            expected = project(workbook, existing['id'])
            checked = reconcile(connection, expected, existing['id'])
            return {**existing['report'], **checked, 'result':'SKIPPED_VERIFIED'}
        if existing and existing['status'] == 'RUNNING':
            raise ImportRejected('An import is running or was interrupted; inspect it before retrying')
        if existing:
            batch_id = existing['id']
            connection.execute(batches.update().where(batches.c.id==batch_id).values(status='RUNNING', completed_at=None, report={}))
        else:
            batch_id = connection.execute(batches.insert().values(source_name=path.name, source_sha256=digest,
                rules_version=RULES_VERSION, status='RUNNING', started_at=datetime.now(timezone.utc), report={})).inserted_primary_key[0]
    try:
        expected = project(workbook, batch_id)
        with engine.begin() as connection:
            if engine.dialect.name == 'postgresql':
                connection.execute(sa.text('LOCK TABLE calendar_days IN EXCLUSIVE MODE'))
            if connection.scalar(sa.select(sa.func.count()).select_from(TABLES['calendar_days'])):
                raise ImportRejected('Different source/rules already imported; updates require reviewed migration or a fresh database')
            for name, table in TABLES.items():
                if name == 'import_batches':
                    continue
                rows = expected[name]
                for offset in range(0, len(rows), 1000):
                    connection.execute(table.insert(), rows[offset:offset+1000])
            report = reconcile(connection, expected, batch_id)
            if engine.dialect.name == 'postgresql':
                # Explicit provenance IDs do not advance PostgreSQL SERIAL sequences.
                # Only synchronize tables whose IDs were supplied by this import.
                for name in ('source_cells', 'calendar_days'):
                    sequence = connection.scalar(sa.text(
                        'SELECT pg_get_serial_sequence(:table_name, :column_name)'),
                        {'table_name': name, 'column_name': 'id'})
                    maximum = connection.scalar(sa.select(sa.func.max(TABLES[name].c.id)))
                    connection.execute(sa.text('SELECT setval(CAST(:sequence AS regclass), :maximum, true)'),
                        {'sequence': sequence, 'maximum': maximum})
            report.update(result='IMPORTED', batch_id=batch_id, source_sha256=digest, rules_version=RULES_VERSION,
                date_coverage={'first':'2025-01-01','last':'2027-12-31','records':1095,'missing':0,'duplicates':0},
                worksheet_counts={s.title:len(source_records(s)) for s in workbook},
                source_field_counts={s.title:{c.value:sum(values[c.value] is not None for _,values in source_records(s)) for c in s[1]} for s in workbook},
                quality_issue_counts=dict(Counter(r['code'] for r in expected['data_quality_issues'])))
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ImportRejected('Source changed while importing; rolled back')
            connection.execute(batches.update().where(batches.c.id==batch_id).values(status='COMPLETED', completed_at=datetime.now(timezone.utc), report=report))
        return report
    except Exception as error:
        with engine.begin() as connection:
            connection.execute(batches.update().where(batches.c.id==batch_id).values(status='FAILED', completed_at=datetime.now(timezone.utc), report={'error_type':type(error).__name__, 'error':str(error)}))
            connection.execute(TABLES['data_quality_issues'].insert().values(batch_id=batch_id, code='IMPORT_FAILED', severity='ERROR', details={'error_type':type(error).__name__}))
        raise
