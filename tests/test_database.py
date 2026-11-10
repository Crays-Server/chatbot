from __future__ import annotations

import hashlib
from pathlib import Path

import openpyxl
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from calendar_db import importer
from calendar_db.schema_v1 import TABLES, metadata
from calendar_db.settings import make_engine

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx'


def migrate(url, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', url)
    monkeypatch.setenv('APP_ENV', 'development')
    config = Config(str(ROOT/'alembic.ini'))
    command.upgrade(config, 'head')
    return config


@pytest.fixture(scope='module')
def imported(tmp_path_factory):
    path = tmp_path_factory.mktemp('db')/'calendar.db'
    url = f'sqlite:///{path.as_posix()}'
    with pytest.MonkeyPatch.context() as patch:
        migrate(url, patch)
        engine = make_engine(url)
        before = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        report = importer.import_workbook(engine, SOURCE)
        assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == before
        yield engine, report
        engine.dispose()


@pytest.mark.parametrize('raw,value,marker,status', [
    ('-',None,'-','NO_TIMING'), ('_',None,'-','NO_TIMING'),
    (None,None,None,'MISSING'), ('',None,'','MISSING'), (' ',None,'','MISSING'),
    (' A ','A','A','AFTER'), ('F','F','F','FULL_DAY'),
    (' 01:30 - 02:30 ','01:30 - 02:30','01:30 - 02:30','RAW_TEXT'),
])
def test_timing_domains(raw,value,marker,status):
    assert importer.normalize_timing(raw) == dict(timing_value=value, normalized_marker=marker, status=status)


def test_actual_import_and_repeat(imported):
    engine, report = imported
    assert report['entity_counts']['calendar_days'] == 1095
    assert report['entity_counts']['rasi_palan'] == 13140
    assert report['entity_counts']['column_mappings'] == 46
    second = importer.import_workbook(engine, SOURCE)
    assert second['result'] == 'SKIPPED_VERIFIED'
    assert second['entity_counts'] == report['entity_counts']
    with engine.connect() as c:
        assert c.scalar(sa.select(sa.func.count()).select_from(TABLES['import_batches'])) == 1


def test_exact_raw_and_approved_overrides(imported):
    engine, _ = imported
    raw, timing, issues = (TABLES[n] for n in ('source_cells','auspicious_timings','data_quality_issues'))
    with engine.connect() as c:
        for address, (original, normalized) in importer.CORRECTIONS.items():
            r = c.execute(sa.select(raw).where(raw.c.worksheet=='FINAL DATA', raw.c.coordinate==address)).mappings().one()
            assert r['raw_value'] == original
            t = c.execute(sa.select(timing).where(timing.c.source_cell_id==r['id'])).mappings().one()
            assert t['timing_value'] == normalized
            i = c.execute(sa.select(issues).where(issues.c.source_cell_id==r['id'],issues.c.code=='APPROVED_CORRECTION')).mappings().one()
            assert i['details']['original'] == original
            assert i['details']['normalized'] == normalized
        r = c.execute(sa.select(raw).where(raw.c.worksheet=='FINAL DATA',raw.c.coordinate=='AA108')).mappings().one()
        assert r['raw_value'] == '_'
        t = c.execute(sa.select(timing).where(timing.c.source_cell_id==r['id'])).mappings().one()
        assert (t['timing_value'],t['normalized_marker'],t['status']) == (None,'-','NO_TIMING')
        r = c.execute(sa.select(raw).where(raw.c.worksheet=='FINAL DATA',raw.c.coordinate=='AP142')).mappings().one()
        assert r['raw_value'] == 'A '
        event = c.execute(sa.select(TABLES['panchangam_events']).where(TABLES['panchangam_events'].c.source_cell_id==r['id'])).mappings().one()
        assert event['value'] == 'Amrita'


def test_festival_not_split_and_blanks_not_negative(imported):
    engine, _ = imported
    with engine.connect() as c:
        labels = c.scalars(sa.select(TABLES['festivals'].c.label)).all()
        assert 'GUDARAVALLI,SANIMAHAPRADOSHAM' in labels
        assert not any(not s.strip() for s in labels)
        obs = TABLES['daily_observances']
        assert c.scalar(sa.select(sa.func.count()).select_from(obs).where(obs.c.kind=='MUHURUTHUM',obs.c.status=='MARKED')) == 186
        assert c.scalar(sa.select(sa.func.count()).select_from(obs).where(obs.c.kind=='MUHURUTHUM',obs.c.status=='UNMARKED',obs.c.value.is_(None))) == 909


def test_rasi_order_and_unicode(imported):
    engine, _ = imported
    with engine.connect() as c:
        rasi = TABLES['rasi_palan']
        assert tuple(c.scalars(sa.select(rasi.c.rasi_name).where(rasi.c.day_id==1).order_by(rasi.c.rasi_id))) == importer.RASIS
        aliases = c.scalars(sa.select(TABLES['query_aliases'].c.phrase)).all()
        assert 'வணக்கம்' in aliases


def test_every_raw_cell_against_independent_workbook_read(imported):
    engine, _ = imported
    workbook = openpyxl.load_workbook(SOURCE, data_only=False)
    with engine.connect() as connection:
        records = connection.execute(sa.select(TABLES['source_cells'])).mappings().all()
    assert len(records) == sum(s.max_row*s.max_column for s in workbook)
    for record in records:
        cell = workbook[record['worksheet']][record['coordinate']]
        assert record['raw_value'] == cell.value
        assert record['python_type'] == type(cell.value).__name__
        assert record['excel_type'] == cell.data_type
        assert record['number_format'] == cell.number_format


def test_projection_keeps_unicode_leading_zeros_and_actual_nulls():
    workbook = openpyxl.load_workbook(SOURCE)
    sheet = workbook['FINAL DATA']
    sheet['AC2'] = '001 தமிழ், punctuation! '
    sheet['Y2'] = None
    projected = importer.project(workbook,1)
    raw = next(r for r in projected['source_cells'] if r['worksheet']=='FINAL DATA' and r['coordinate']=='AC2')
    assert raw['raw_value'] == '001 தமிழ், punctuation! '
    prediction = next(r for r in projected['rasi_palan'] if r['source_cell_id']==raw['id'])
    assert prediction['prediction_text'] == raw['raw_value']
    assert prediction['normalized_text'] == '001 தமிழ், punctuation!'
    timing = next(r for r in projected['auspicious_timings'] if r['day_id']==1 and r['kind']=='NALLA' and r['period']=='MORNING')
    assert timing['status'] == 'MISSING'
    assert timing['normalized_marker'] is None
    assert timing['timing_value'] is None


@pytest.mark.parametrize('mutation,match', [('duplicate','Duplicate'),('invalid','Invalid date'),('missing','Coverage'),('correction','Correction'),('flag','Unknown applicability'),('mapping','Invalid configured')])
def test_reject_bad_sources(mutation,match):
    workbook = openpyxl.load_workbook(SOURCE)
    sheet = workbook['FINAL DATA']
    if mutation == 'duplicate':
        sheet['B3'] = 1
        sheet['H3'] = 'Wed'
    elif mutation == 'invalid':
        sheet['B2'] = 32
    elif mutation == 'missing':
        for c in sheet[2]:
            c.value = None
    elif mutation == 'correction':
        sheet['Z980'] = 'unexpected'
    elif mutation == 'flag':
        sheet['AQ2'] = 'No'
    else:
        workbook['COLUMN MAPPING']['B2'] = 'MISSING HEADER'
    with pytest.raises(importer.ImportRejected, match=match):
        importer.project(workbook,1)


def test_migrations_up_down(tmp_path,monkeypatch):
    url = f'sqlite:///{(tmp_path/"migrations.db").as_posix()}'
    config = migrate(url,monkeypatch)
    command.upgrade(config,'head')
    engine = make_engine(url)
    assert set(TABLES).issubset(sa.inspect(engine).get_table_names())
    engine.dispose()
    command.downgrade(config,'base')
    engine = make_engine(url)
    assert not (set(TABLES) & set(sa.inspect(engine).get_table_names()))
    engine.dispose()


def test_constraints(imported):
    engine, _ = imported
    with engine.connect() as c:
        original = dict(c.execute(sa.select(TABLES['calendar_days']).limit(1)).mappings().one())
    original.pop('id')
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(TABLES['calendar_days'].insert().values(**original))
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(TABLES['rasi_palan'].insert().values(day_id=999999,rasi_id=1,rasi_name='Mesham',prediction_text='x',normalized_text='x',source_cell_id=1))
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(TABLES['rasi_palan'].update().where(TABLES['rasi_palan'].c.id==1).values(rasi_id=13))
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(TABLES['auspicious_timings'].update().where(TABLES['auspicious_timings'].c.id==1).values(status='NO_TIMING',timing_value='bad'))


def test_transaction_rollback(tmp_path,monkeypatch):
    url = f'sqlite:///{(tmp_path/"rollback.db").as_posix()}'
    migrate(url,monkeypatch)
    engine = make_engine(url)
    original = importer.reconcile
    def fail(*args):
        raise importer.ImportRejected('Injected reconciliation failure')
    monkeypatch.setattr(importer,'reconcile',fail)
    with pytest.raises(importer.ImportRejected,match='Injected'):
        importer.import_workbook(engine,SOURCE)
    with engine.connect() as c:
        for name in ('source_cells','calendar_days','rasi_palan','chatbot_intents'):
            assert c.scalar(sa.select(sa.func.count()).select_from(TABLES[name])) == 0
        assert c.scalar(sa.select(TABLES['import_batches'].c.status)) == 'FAILED'
        assert c.scalar(sa.select(TABLES['data_quality_issues'].c.code)) == 'IMPORT_FAILED'
    monkeypatch.setattr(importer,'reconcile',original)
    assert importer.import_workbook(engine,SOURCE)['result'] == 'IMPORTED'
    engine.dispose()


def test_repeat_detects_corruption(imported):
    engine, _ = imported
    table = TABLES['rasi_palan']
    with engine.begin() as c:
        original = c.scalar(sa.select(table.c.prediction_text).where(table.c.id==1))
        c.execute(table.update().where(table.c.id==1).values(prediction_text='tampered'))
    try:
        with pytest.raises(importer.ImportRejected,match='reconciliation'):
            importer.import_workbook(engine,SOURCE)
    finally:
        with engine.begin() as c:
            c.execute(table.update().where(table.c.id==1).values(prediction_text=original))


def test_production_requires_postgresql(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    with pytest.raises(ValueError,match='PostgreSQL'):
        make_engine('sqlite:///:memory:')


def test_changed_rules_rejected_without_overwriting(imported,monkeypatch):
    engine, report = imported
    monkeypatch.setattr(importer,'RULES_VERSION','unapproved-test-rule-version')
    with pytest.raises(importer.ImportRejected,match='Different source/rules'):
        importer.import_workbook(engine,SOURCE)
    with engine.connect() as c:
        assert c.scalar(sa.select(sa.func.count()).select_from(TABLES['calendar_days'])) == report['entity_counts']['calendar_days']
        assert c.scalar(sa.select(sa.func.count()).select_from(TABLES['import_batches']).where(TABLES['import_batches'].c.status=='FAILED')) == 1


def test_postgresql_ddl_compiles():
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable, CreateIndex
    for table in metadata.sorted_tables:
        assert str(CreateTable(table).compile(dialect=postgresql.dialect()))
        for index in table.indexes:
            assert str(CreateIndex(index).compile(dialect=postgresql.dialect()))
