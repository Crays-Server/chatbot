"""Meaningful case assertions for HTTP, fault and isolated component checks."""
from __future__ import annotations
import copy
import inspect
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date,datetime,timezone
from unittest.mock import patch

import httpx
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlalchemy.exc import OperationalError, IntegrityError

from calendar_chat.api import create_app
from calendar_chat.conversation import ConversationState,SessionStore
from calendar_chat.repository import Repository,SourceReconciliationError
from calendar_chat.translation import Terminology
from calendar_chat.event_time import normalize_end
from calendar_chat import language as language_module
from calendar_db.schema_v1 import TABLES as T
from .oracle import CASES

_frozen=None


def frozen():
    global _frozen
    if _frozen is None:
        _frozen=json.loads((CASES/'source-fixtures.json').read_text(encoding='utf-8'))
    return _frozen


def content_oracle(actual,expected,language):
    data=frozen(); terms=data['terminology']; answer=actual['answer']
    if language=='ta':
        for display in actual.get('display',[]):
            field=display['field']; original=display['original']
            category='nakshatra' if field=='chandrashtamam' else field
            if field=='rasi_palan' and original in terms['values']['rasi']['ta']: category='rasi'
            mapped=terms['values'].get(category,{}).get('ta',{}).get(original)
            if mapped:
                assert display['text']==mapped and mapped in answer,f'Tamil term differs from approved mapping: {original}'
    rows=expected.get('records',[])
    if expected.get('intent')=='nalla_neram':
        for row in rows:
            key=row['period'].lower()+'_'+row['kind'].lower()
            assert terms['labels'][key][language] in answer,'Timing label missing/wrong language'
            if row['timing_value'] and row['status']=='RAW_TEXT':
                assert row['timing_value'] in answer,'Timing string changed'
    day=expected.get('day',{}).get('date')
    if day and expected.get('intent') in ('thithi','nakshatra','panchangam'):
        from datetime import timedelta
        by_date={r['date']:r['id'] for r in data['calendar_days']}
        next_date=date.fromisoformat(day)+timedelta(days=1)
        next_id=by_date.get(str(next_date))
        following=[r for r in data['panchangam_events'] if r['day_id']==next_id]
        contexts=actual['data']['timing_context']
        for kind in ('TITHI','NAKSHATRA'):
            group=sorted([r for r in rows if r.get('kind')==kind],key=lambda r:r['sequence'])
            next_group=sorted([r for r in following if r['kind']==kind],key=lambda r:r['sequence'])
            last=None; own={}
            for row in group:
                clock=row.get('timing_value')
                if row.get('timing_status')=='RAW_TEXT':
                    try: clock_time=datetime.strptime(clock.strip().upper(),'%I:%M %p').time()
                    except (ValueError,AttributeError): continue
                    point=datetime.combine(date.fromisoformat(day),clock_time)
                    while last and point<last: point+=timedelta(days=1)
                    own[row['id']]=point; last=point
            for row in group:
                observed=contexts[str(row['id'])]['end_time']; expected_end=own.get(row['id'])
                if row['timing_status']=='AFTER' and next_group and next_group[0]['value']==row['value'] and next_group[0]['timing_status']=='RAW_TEXT':
                    try: expected_end=datetime.combine(next_date,datetime.strptime(next_group[0]['timing_value'].strip().upper(),'%I:%M %p').time())
                    except ValueError: expected_end=None
                    prior=next((r for r in group if r['sequence']==row['sequence']-1),None)
                    if expected_end and prior and prior['id'] in own and expected_end<own[prior['id']]: expected_end=None
                assert (observed['iso'] if observed else None)==(expected_end.isoformat() if expected_end else None),'Transition differs from independent source-clock oracle'
                if observed:
                    assert observed['source_clock'] in answer and observed['timezone'] is None


def check_answer(actual,expected,language=None):
    assert actual.get('answer'), 'Empty answer'
    for key in ('status','intent'):
        if key in expected: assert actual.get(key)==expected[key],f'{key}: expected {expected[key]!r}, actual {actual.get(key)!r}'
    if language and language not in ('multi','n/a'): assert actual.get('response_language')==language,f'language: {actual.get("response_language")} != {language}'
    if 'day' in expected:
        assert actual.get('data',{}).get('day')==expected['day'],'Calendar record mismatch'
    if 'records' in expected:
        assert actual.get('data',{}).get('records')==expected['records'],'Database child records differ from frozen SQL oracle'
    for field in ('display','diagnostics'):
        assert field in actual,f'Missing response field {field}'
    # Actual Tamil content, not just the response_language label.
    if language=='ta': assert any('\u0b80'<=ch<='\u0bff' for ch in actual['answer']),'Tamil answer lacks Tamil text'
    for display in actual.get('display',[]):
        if display.get('translation_status')=='UNTRANSLATED':
            assert display['original'] in actual['answer'],'Unknown translation lost original text'
    content_oracle(actual,expected,language)


def engine_copy(snapshot):
    engine=sa.create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    with sqlite3.connect(str(snapshot)) as source:
        raw=engine.raw_connection()
        source.backup(raw.driver_connection)
        raw.driver_connection.execute('PRAGMA foreign_keys=ON')
        raw.close()
    return engine


def app_client(engine,**options):
    if 'rate_limit_requests' in inspect.signature(create_app).parameters:
        options.setdefault('rate_limit_requests',0)
    return TestClient(create_app(engine,clock=lambda:date(2026,10,23),**options),raise_server_exceptions=False)


def component(case,snapshot):
    method=case['test_method']; exp=case['expected']; actual={}
    if method=='end_clock':
        value=normalize_end({'id':1,'timing_value':case['clock_value'],'timing_status':'RAW_TEXT'},date(2026,10,23))
        assert (value['time'] if value else None)==exp['time']
        return {'normalized':value}
    if method=='timezone':
        moment=datetime.fromisoformat(case['utc'])
        class Clock:
            @staticmethod
            def now(tz): return moment.astimezone(tz)
        with patch.object(language_module,'datetime',Clock): observed=str(language_module.local_today())
        assert observed==exp['local_date']
        return {'local_date':observed}
    if method=='terminology':
        value=Terminology().value(exp['category'],exp['original'],'ta')
        assert value['text']==exp['ta'] and value['original']==exp['original'] and value['translated']
        assert value.get('reference')
        return value
    if method=='session_expiry':
        now=[0]; store=SessionStore(ttl_seconds=exp['ttl'],clock=lambda:now[0])
        with store.session(None) as (token,state): state.preferred_language='ta'
        now[0]=exp['ttl']+1
        with store.session(token) as (new,state):
            assert new!=token and state.preferred_language is None
        return {'expired':True,'ttl':exp['ttl']}
    if method in ('rate_limit','fault','isolation','concurrent_sessions'):
        engine=engine_copy(snapshot)
        try:
            if method=='rate_limit':
                assert 'rate_limit_requests' in inspect.signature(create_app).parameters,'No application rate limiter is implemented'
                with app_client(engine,rate_limit_requests=exp['limit']) as client:
                    codes=[client.post('/api/chat',json={'message':'help'}).status_code for _ in range(exp['limit']+1)]
                    assert codes[:-1]==[200]*exp['limit'] and codes[-1]==429,codes
                return {'http_codes':codes}
            if method in ('isolation','concurrent_sessions'):
                signs=exp.get('signs') or [exp['rasi_a'],exp['rasi_b']]
                names=['Mesham','Rishabam','Mithunam','Kadagam','Simmam','Kanni','Thulam','Viruchigam','Dhanusu','Makaram','Kumbam','Meenam']
                with app_client(engine) as owner:
                    def user(sign):
                        with http_dummy(owner.app) as client:
                            client.post('/api/chat',json={'message':'horoscope','language':'en'})
                            client.post('/api/chat',json={'message':names[sign-1]})
                            result=client.post('/api/chat',json={'message':'today'}).json()
                            assert result['intent']=='rasi_palan' and result['data']['records'][0]['rasi_id']==sign
                            return result['data']['records'][0]['rasi_id']
                    if method=='concurrent_sessions':
                        with ThreadPoolExecutor(max_workers=2) as pool: observed=list(pool.map(user,signs))
                    else: observed=[user(s) for s in signs]
                return {'independent_signs':observed}
            return fault(case,engine)
        finally: engine.dispose()
    raise AssertionError('Unknown component method '+method)


class http_dummy:
    """Separate cookie jar without re-running the already-active app lifespan."""
    def __init__(self,app): self.client=TestClient(app,raise_server_exceptions=False)
    def __enter__(self): return self.client
    def __exit__(self,*args): self.client.close()


def fault(case,engine):
    name=case['expected']['fault']
    with app_client(engine) as client:
        chat=client.app.state.chat
        query='2026-11-08 festival'
        if name in ('db_timeout','db_unavailable','missing_table'):
            if name=='missing_table':
                with engine.begin() as c: c.exec_driver_sql('DROP TABLE panchangam_events')
                response=client.post('/api/chat',json={'message':'today thithi'})
            else:
                with patch.object(chat.repo,'day',side_effect=OperationalError('QA_SECRET_SQL',{},Exception(name))):
                    response=client.post('/api/chat',json={'message':'today thithi'})
            assert response.status_code==503
            assert 'QA_SECRET_SQL' not in response.text and 'Traceback' not in response.text
        elif name in ('missing_raw_date','missing_mapping','corrupt_source','invalid_source_type','duplicate_festival','bad_join'):
            if name=='missing_mapping': chat.repo.source_columns.pop('FESTIVAL / SPECIAL DAY')
            elif name in ('missing_raw_date','corrupt_source','invalid_source_type'):
                with engine.begin() as c:
                    raw=T['source_cells']; cond=sa.and_(raw.c.worksheet=='FINAL DATA',raw.c.coordinate=='J678')
                    if name=='missing_raw_date': c.execute(raw.update().where(cond).values(header='QA_MISSING_SOURCE_HEADER'))
                    else: c.execute(raw.update().where(cond).values(raw_value=123 if name=='invalid_source_type' else 'QA_SOURCE_DIFFERENCE'))
            elif name=='duplicate_festival':
                with engine.connect() as c: row=dict(c.execute(sa.select(T['festivals']).limit(1)).mappings().one())
                row.pop('id')
                try:
                    with engine.begin() as c: c.execute(T['festivals'].insert().values(**row))
                except IntegrityError: return {'constraint':'duplicate rejected'}
                raise AssertionError('Duplicate source festival was accepted')
            else:
                original=chat.repo.search_festivals
                chat.repo.search_festivals=lambda *a,**k:original(date(2025,1,1),date(2025,1,1),'FESTIVAL_SPECIAL_DAY')
            response=client.post('/api/chat',json={'message':query})
            assert response.status_code==503,response.text
        elif name in ('missing_prediction','missing_event'):
            table='rasi_palan' if name=='missing_prediction' else 'panchangam_events'
            original=chat.repo.rows
            with patch.object(chat.repo,'rows',side_effect=lambda n,*a,**k:[] if n==table else original(n,*a,**k)):
                response=client.post('/api/chat',json={'message':'today Kadagam horoscope' if name=='missing_prediction' else 'today thithi'})
            assert response.status_code==200 and response.json()['status']=='no_results'
        elif name in ('null_timing','underscore','dash','invalid_clock','missing_next_date'):
            from calendar_db.importer import normalize_timing
            if name in ('underscore','dash','null_timing'):
                raw={'underscore':'_','dash':'-','null_timing':None}[name]; value=normalize_timing(raw)
                assert value['timing_value'] is None
                assert value['status']==('MISSING' if raw is None else 'NO_TIMING')
                return value
            response=client.post('/api/chat',json={'message':'2027-12-31 thithi'})
            for context in response.json()['data']['timing_context'].values():
                if name=='missing_next_date' and context['source_timing'] is None: assert context['end_time'] is None
            if name=='invalid_clock':
                assert normalize_end({'id':1,'timing_value':'25:99 PM','timing_status':'RAW_TEXT'},date(2026,1,1)) is None
        elif name in ('unknown_yogam','unknown_festival','unknown_prediction','translation_unknown'):
            category={'unknown_yogam':'yogam','unknown_festival':'festival','unknown_prediction':'rasi_palan','translation_unknown':'nakshatra'}[name]
            value=chat.terms.value(category,'QA_UNVERIFIED_TEXT','ta')
            assert value['text']=='QA_UNVERIFIED_TEXT' and value['translation_status']=='UNTRANSLATED'
            return value
        elif name=='session_capacity':
            from calendar_chat.conversation import SessionCapacityError
            client.app.state.sessions=SessionStore(max_sessions=0)
            response=client.post('/api/chat',json={'message':'today thithi'})
            assert response.status_code==503 and response.json()['diagnostics']['code']=='SESSION_CAPACITY'
        elif name=='translation_exception':
            with patch.object(chat.terms,'value',side_effect=RuntimeError('QA_TRANSLATOR_SECRET')):
                response=client.post('/api/chat',json={'message':'today thithi'})
            assert response.status_code==503,'Translation/service failure is not a structured unavailable response'
            assert 'QA_TRANSLATOR_SECRET' not in response.text
        else:
            import tempfile
            from pathlib import Path
            data=copy.deepcopy(chat.terms.data)
            if name=='incomplete_translation': del data['labels']['thithi']['ta']
            elif name=='translation_draft': data['description_translations']=[{'category':'rasi_palan','original':'TEST','language':'ta','text':'வரைவு','status':'draft','source_reference':'QA draft'}]
            elif name=='duplicate_translation':
                data['description_translations']=[{'category':'rasi_palan','original':'TEST','language':'ta','text':text,'status':'verified','source_reference':'QA conflicting approvals'} for text in ('முதல்','இரண்டாம்')]
            with tempfile.TemporaryDirectory(prefix='omtc-terms-') as folder:
                path=Path(folder)/'terms.json'; path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
                if name in ('incomplete_translation','duplicate_translation'):
                    try: Terminology(path)
                    except ValueError: return {'rejected':name}
                    raise AssertionError('Ambiguous/incomplete terminology silently accepted')
                assert Terminology(path).value('rasi_palan','TEST','ta')['text']=='TEST'
                return {'draft_ignored':True}
        return {'http':response.status_code,'response':response.json() if response.headers.get('content-type','').startswith('application/json') else response.text}
