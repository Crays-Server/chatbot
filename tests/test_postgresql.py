"""Real PostgreSQL tests, isolated in uniquely named schemas, never public tables."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
import os
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError, DBAPIError

from calendar_db import importer
from calendar_db.schema_v1 import TABLES
from calendar_db.settings import make_engine
from calendar_chat.api import create_app
from calendar_chat.repository import Repository
from calendar_chat.service import ChatService

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'CALENDAR_2025-2026-2027_TEXT_CHATBOT_READY.xlsx'


@pytest.fixture(scope='module')
def pg():
    url = os.environ.get('OMTC_POSTGRES_TEST_URL')
    if not url:
        pytest.skip('Set OMTC_POSTGRES_TEST_URL to run real PostgreSQL integration tests')
    parsed = sa.engine.make_url(url)
    if parsed.drivername != 'postgresql+psycopg':
        pytest.fail('Integration tests require postgresql+psycopg')
    schema = 'omtc_test_' + uuid.uuid4().hex
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('APP_ENV', 'production')
        admin = make_engine(url)
        with admin.begin() as connection:
            connection.exec_driver_sql(f'CREATE SCHEMA {schema}')
        query = dict(parsed.query)
        query['options'] = f'-c search_path={schema}'
        isolated_url = parsed.set(query=query).render_as_string(hide_password=False)
        patch.setenv('DATABASE_URL', isolated_url)
        engine = make_engine(isolated_url)
        config = Config(str(ROOT / 'alembic.ini'))
        try:
            command.upgrade(config, 'head')
            command.upgrade(config, 'head')
            before = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
            report = importer.import_workbook(engine, SOURCE)
            assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == before
            yield engine, report, config
        finally:
            engine.dispose()
            with admin.begin() as connection:
                # Schema name generated above, never derived from a user target.
                connection.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')
            admin.dispose()


def test_postgresql_import_reimport_and_provenance(pg):
    engine, report, _ = pg
    assert report['entity_counts']['calendar_days'] == 1095
    assert report['entity_counts']['rasi_palan'] == 13140
    assert importer.import_workbook(engine, SOURCE)['result'] == 'SKIPPED_VERIFIED'
    with engine.connect() as connection:
        assert connection.scalar(sa.text('SHOW server_encoding')) == 'UTF8'
        raw = TABLES['source_cells']
        row = connection.execute(sa.select(raw).where(raw.c.worksheet == 'FINAL DATA', raw.c.coordinate == 'Z980')).mappings().one()
        assert row['raw_value'] == importer.CORRECTIONS['Z980'][0]
        assert connection.scalar(sa.select(sa.func.count()).select_from(raw)) == report['entity_counts']['source_cells']
        for name in ('source_cells', 'calendar_days'):
            sequence = connection.scalar(sa.text("SELECT pg_get_serial_sequence(:name, 'id')"), {'name': name})
            maximum = connection.scalar(sa.select(sa.func.max(TABLES[name].c.id)))
            assert connection.scalar(sa.text('SELECT nextval(CAST(:sequence AS regclass))'), {'sequence': sequence}) > maximum


def test_postgresql_constraints_and_timeouts(pg):
    engine, _, _ = pg
    with engine.connect() as connection:
        assert connection.scalar(sa.text('SHOW statement_timeout')) == '2min'
        assert connection.scalar(sa.text('SHOW lock_timeout')) == '15s'
        row = dict(connection.execute(sa.select(TABLES['calendar_days']).limit(1)).mappings().one())
    row.pop('id')
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(TABLES['calendar_days'].insert().values(**row))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(TABLES['rasi_palan'].insert().values(day_id=999999, rasi_id=1, rasi_name='x', prediction_text='x', normalized_text='x', source_cell_id=1))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(TABLES['rasi_palan'].update().where(TABLES['rasi_palan'].c.id == 1).values(rasi_id=13))
    with engine.begin() as blocker:
        blocker.exec_driver_sql('LOCK TABLE calendar_days IN ACCESS EXCLUSIVE MODE')
        with pytest.raises(DBAPIError), engine.begin() as waiting:
            waiting.exec_driver_sql("SET LOCAL lock_timeout = '100ms'")
            waiting.execute(sa.select(TABLES['calendar_days']).limit(1))
    assert engine.pool.size() == 5


def test_postgresql_pool_reconnects_after_idle_backend_loss(pg):
    engine, _, _ = pg
    # Use a separate engine to terminate only a connection owned by this test.
    victim = make_engine(engine.url.render_as_string(hide_password=False))
    try:
        with victim.connect() as connection:
            pid = connection.scalar(sa.text('SELECT pg_backend_pid()'))
        with engine.connect() as connection:
            assert connection.scalar(sa.text('SELECT pg_terminate_backend(:pid)'), {'pid': pid})
        with victim.connect() as connection:
            assert connection.scalar(sa.text('SELECT pg_backend_pid()')) != pid
            assert connection.scalar(sa.text('SELECT 1')) == 1
    finally:
        victim.dispose()


QUERIES = ['2026-10-23 calendar', '2026-10-23 panchangam', '2026-10-23 thithi',
           '2026-10-23 nakshatra', '2026-10-23 yogam', '2026-10-23 nalla neram',
           '2026-10-23 morning gowri nalla neram', '2026-10-23 muhurtham',
           '2026-10-23 vasthu', '2026-10-23 kari', '2026-10-23 chandrashtamam',
           '2026-10-23 Mesham horoscope', 'Diwali 2026', 'important days 2026']


@pytest.mark.parametrize('language', ['ta', 'tanglish', 'en'])
def test_postgresql_matches_sqlite_all_query_families(pg, language):
    engine, _, _ = pg
    # Independent read-only oracle, deliberately not production engine settings.
    sqlite = sa.create_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    try:
        pg_service = ChatService(Repository(engine), clock=lambda: date(2026, 10, 23))
        local = ChatService(Repository(sqlite), clock=lambda: date(2026, 10, 23))
        for query in QUERIES:
            actual = pg_service.answer(query, language)
            expected = local.answer(query, language)
            # Surrogate child IDs may differ by database; semantic source facts may not.
            def semantic(value):
                if isinstance(value, dict):
                    return {key: semantic(item) for key, item in value.items() if key not in ('id', 'event_id', 'batch_id')}
                if isinstance(value, list):
                    return [semantic(item) for item in value]
                return value
            assert actual['status'] == expected['status']
            assert actual['status'] in ('ok', 'no_results')
            assert actual['answer'] == expected['answer']
            assert semantic(actual['data']) == semantic(expected['data'])
    finally:
        sqlite.dispose()


def test_postgresql_concurrent_reads_and_http_followups(pg):
    engine, _, _ = pg
    def read(_):
        return Repository(engine).day(date(2026, 10, 23))['date']
    with ThreadPoolExecutor(max_workers=8) as executor:
        assert list(executor.map(read, range(24))) == [date(2026, 10, 23)] * 24
    with TestClient(create_app(engine, clock=lambda: date(2026, 10, 23)), base_url='https://testserver') as client:
        assert client.post('/api/chat', json={'message': 'When is Diwali?'}).status_code == 200
        response = client.post('/api/chat', json={'message': 'In 2025'}).json()
        assert response['data']['records'][0]['date'] == '2025-10-20'


def test_postgresql_concurrent_reimports_are_verified(pg):
    engine, _, _ = pg
    with ThreadPoolExecutor(max_workers=2) as executor:
        reports = list(executor.map(lambda _: importer.import_workbook(engine, SOURCE), range(2)))
    assert [report['result'] for report in reports] == ['SKIPPED_VERIFIED'] * 2
    with engine.connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(TABLES['import_batches'])) == 1


def test_postgresql_changed_rules_and_corruption_rejected(pg, monkeypatch):
    engine, _, _ = pg
    with monkeypatch.context() as patch:
        patch.setattr(importer, 'RULES_VERSION', 'rejected-test-version')
        with pytest.raises(importer.ImportRejected, match='Different source/rules'):
            importer.import_workbook(engine, SOURCE)
    table = TABLES['rasi_palan']
    with engine.begin() as connection:
        original = connection.scalar(sa.select(table.c.prediction_text).where(table.c.id == 1))
        connection.execute(table.update().where(table.c.id == 1).values(prediction_text='tampered'))
    try:
        with pytest.raises(importer.ImportRejected, match='reconciliation'):
            importer.import_workbook(engine, SOURCE)
    finally:
        with engine.begin() as connection:
            connection.execute(table.update().where(table.c.id == 1).values(prediction_text=original))


def test_postgresql_failed_import_rolls_back_and_retries(pg, monkeypatch):
    engine, _, _ = pg
    # A second isolated schema exercises failure without changing the imported fixture.
    schema = 'omtc_failure_' + uuid.uuid4().hex
    with engine.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA {schema}')
    parsed = engine.url.set(query={'options': f'-c search_path={schema}'})
    url = parsed.render_as_string(hide_password=False)
    temporary = make_engine(url)
    original = importer.reconcile
    try:
        monkeypatch.setenv('DATABASE_URL', url)
        command.upgrade(Config(str(ROOT / 'alembic.ini')), 'head')
        def fail(*args):
            raise importer.ImportRejected('Injected reconciliation failure')
        monkeypatch.setattr(importer, 'reconcile', fail)
        with pytest.raises(importer.ImportRejected, match='Injected'):
            importer.import_workbook(temporary, SOURCE)
        with temporary.connect() as connection:
            assert connection.scalar(sa.select(sa.func.count()).select_from(TABLES['source_cells'])) == 0
            assert connection.scalar(sa.select(TABLES['import_batches'].c.status)) == 'FAILED'
        monkeypatch.setattr(importer, 'reconcile', original)
        assert importer.import_workbook(temporary, SOURCE)['result'] == 'IMPORTED'
        command.downgrade(Config(str(ROOT / 'alembic.ini')), 'base')
        assert not set(TABLES).intersection(sa.inspect(temporary).get_table_names())
    finally:
        temporary.dispose()
        with engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')


def test_postgresql_source_backed_tithi_occurrence(pg):
    engine, _, _ = pg
    rows=Repository(engine).next_tithi('AMAVASYA',date(2026,11,10),date(2027,12,31))
    assert {row['date'] for row in rows}=={date(2026,12,8),date(2026,12,9)}
    assert all(row['source_cell_id'] and row['value']=='AMAVASYA' for row in rows)


def test_postgresql_private_document_lifecycle_and_retrieval(pg, tmp_path):
    from calendar_chat.rag.document_ingestion import DocumentService
    from calendar_chat.rag.storage import LocalStorage
    from calendar_chat.rag.embeddings import HashEmbeddings
    from calendar_chat.rag.vector_store import MemoryVectors
    from calendar_chat.rag.hybrid_search import Indexer, HybridSearch
    from calendar_chat.rag.reranker import LexicalReranker
    from calendar_chat.security import Identity
    from fastapi import HTTPException
    engine, _, _ = pg
    embeddings=HashEmbeddings()
    vectors=MemoryVectors(128)
    documents=DocumentService(engine,LocalStorage(tmp_path/'objects'),Indexer(embeddings,vectors))
    writer=Identity('pg-editor','pg-tenant',('Editor',))
    reader=Identity('pg-reader','pg-tenant',('User',))
    text='தமிழ் இலக்கியம் வளமான மரபைக் கொண்டுள்ளது. Tamil literature has a classical tradition.'
    row=documents.upload(text.encode(),'text/plain','PostgreSQL knowledge','fixture',writer,allowed_roles=['User'])
    assert documents.process(row['id'])
    assert documents.get(row['id'],reader)['status']=='READY'
    assert documents.upload(text.encode(),'text/plain','PostgreSQL knowledge','fixture',writer,allowed_roles=['User'])['id']==row['id']
    search=HybridSearch(documents,embeddings,vectors,LexicalReranker())
    found=search.search('Tamil literature',reader)
    assert found and found[0]['text']==text
    assert not search.search('Tamil literature',Identity('pg-reader','foreign-tenant',('Admin',)))
    version=documents.upload((text+' Additional evidence.').encode(),'text/plain','Version two','fixture',writer,replaces=row['id'])
    assert version['version']==2
    documents.reindex(row['id'],writer)
    assert documents.process(row['id'])
    documents.delete(row['id'],writer)
    with pytest.raises(HTTPException) as error:
        documents.get(row['id'],reader)
    assert error.value.status_code==404
    assert not search.search('Tamil literature',reader)
