"""Model contract tests use declared fixtures, never claim real model quality."""
from datetime import date
import json
from types import SimpleNamespace

import httpx
import pytest

from calendar_chat.ai.context_resolver import ContextResolver, ResolutionError
from calendar_chat.ai.entity_extractor import SemanticUnderstanding, make_understanding
from calendar_chat.ai.model_provider import VLLMProvider, DisabledProvider
from calendar_chat.ai.orchestrator import Orchestrator
from calendar_chat.ai.prompt_manager import understanding_prompt
from calendar_chat.ai.schemas import Understanding
from calendar_chat.conversation import ConversationState
from calendar_chat.repository import Repository
from calendar_chat.security import Identity
from calendar_chat.service import ChatService
from calendar_chat.api import create_app
from fastapi.testclient import TestClient
from calendar_db.settings import make_engine


TODAY=date(2026,11,10)
PONGAL=date(2027,1,15)


@pytest.fixture(scope='module')
def calendar():
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    yield ChatService(Repository(engine),clock=lambda:TODAY)
    engine.dispose()


def proposal(intent,festival=None,rasi=None,kind='none',**changes):
    return {'intent':intent,'entities':{'festival':festival,'rasi':rasi},
            'date_reference':{'kind':kind},'confidence':.95,**changes}


def model_bot(calendar,output):
    calls=[]
    def respond(request):
        body=json.loads(request.content)
        calls.append(body)
        value=output(body) if callable(output) else output
        if isinstance(value,Exception):
            raise value
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{
            'content':value if isinstance(value,str) else json.dumps(value)}}],
            'usage':{'prompt_tokens':100,'completion_tokens':100}})
    provider=VLLMProvider('http://fixture.invalid/v1',client=httpx.Client(transport=httpx.MockTransport(respond)),retries=0)
    bot=Orchestrator(calendar,enabled=True,understanding=SemanticUnderstanding(provider))
    return bot,calls


@pytest.mark.parametrize('query,language',[
    ('Pongal aniku enna rasipalan for me','tanglish'),
    ('Pongal day rasi palan sollunga','tanglish'),
    ('What is the Rasi Palan on Pongal?','en'),
    ('பொங்கல் அன்று என்ன ராசிபலன்?','ta'),
])
def test_primary_action_and_festival_modifier(calendar,query,language):
    bot,calls=model_bot(calendar,proposal('rasi_palan','Pongal',kind='festival',
        needs_clarification=True,missing_parameters=['rasi'],resolved_date='2099-01-01'))
    state=ConversationState()
    result=bot.answer(query,language,state)
    assert result['intent']=='rasi_palan' and result['status']=='clarification'
    assert result['response_language']==language
    assert result['data']=={}  # no generic festival or fabricated prediction
    assert state.pending.dates.start==PONGAL and state.pending.missing==['rasi']
    assert '2027-01-15' in result['answer']
    assert result['diagnostics']['understanding']['method']=='llm_structured'
    assert result['diagnostics']['understanding']['resolved_date']=='2027-01-15'
    assert calls and calls[0]['response_format']=={'type':'json_object'}


def test_local_composition_is_labelled_not_a_model(calendar):
    bot=Orchestrator(calendar)
    state=ConversationState()
    result=bot.answer('Pongal aniku enna rasipalan for me',state=state)
    assert result['response_language']=='tanglish'
    assert result['intent']=='rasi_palan' and state.pending.dates.start==PONGAL
    assert result['diagnostics']['understanding']['method']=='deterministic_composition'
    followup=bot.answer('Mesham',state=state)
    assert followup['status']=='ok'
    row=followup['data']['records'][0]
    assert followup['data']['day']['date']==PONGAL and row['rasi_id']==1
    assert row in calendar.repo.rows('rasi_palan',calendar.repo.day(PONGAL)['id'],rasi_id=1)


@pytest.mark.parametrize('query,intent,festival,kind',[
    ('When is Pongal?','festival_search','Pongal','festival'),
    ('What is the Tithi on Pongal?','tithi_search','Pongal','festival'),
    ('Tomorrow enna natchathiram?','nakshatra_search',None,'tomorrow'),
    ('Enaku inniku nalla neram enna?','nalla_neram',None,'today'),
    ('What is my Rasi Palan today?','rasi_palan',None,'today'),
    ('What is special on Pongal?','festival_information','Pongal','festival'),
])
def test_semantic_intents_execute_only_repository_services(calendar,query,intent,festival,kind):
    bot,_=model_bot(calendar,proposal(intent,festival,kind=kind))
    state=ConversationState()
    result=bot.answer(query,'en',state)
    assert result['status'] in ('ok','clarification')
    if result['status']=='ok':
        target=PONGAL if festival else date(2026,11,11) if kind=='tomorrow' else TODAY
        if 'day' in result['data']:
            assert result['data']['day']==calendar.repo.day(target)
        else:
            assert result['data']['records'][0]['date']==target
    else:
        assert state.pending.intent=='rasi_palan' and state.pending.missing==['rasi']


def test_knowledge_action_and_private_acl_gate(calendar):
    bot,_=model_bot(calendar,proposal('knowledge_search','Pongal'))
    hit=[]
    bot.knowledge=SimpleNamespace(answer=lambda q,r,u:hit.append(u.tenant) or r)
    result=bot.answer('Explain the significance of Pongal.','en',ConversationState())
    assert result['intent']=='knowledge' and result['status']=='unavailable' and not hit
    bot.answer('Explain Pongal.','en',ConversationState(),Identity('u','authorized-tenant',('User',)))
    assert hit==['authorized-tenant']


def test_context_personal_rasi_and_reference_sequence(calendar):
    outputs=[proposal('festival','Pongal',kind='festival'),
             proposal('rasi_palan',kind='previous_answer',is_follow_up=True),
             proposal('rasi_palan',rasi='Mesham',is_follow_up=True),
             proposal('festival','Diwali',kind='festival',is_follow_up=True),
             proposal('weekday',kind='previous_answer',is_follow_up=True)]
    bot,_=model_bot(calendar,lambda body:outputs.pop(0))
    state=ConversationState()
    bot.answer('When is Pongal?','en',state)
    missing=bot.answer('What is the Rasi Palan that day?',state=state)
    assert missing['status']=='clarification' and state.pending.dates.start==PONGAL
    found=bot.answer('Mesham',state=state)
    assert found['data']['day']['date']==PONGAL and found['data']['records'][0]['rasi_id']==1
    diwali=bot.answer('What about Diwali?',state=state)
    assert diwali['data']['records'][0]['date']==date(2027,10,28)
    assert bot.answer('Which weekday is that?',state=state)['answer']=='Thursday, 2027-10-28.'


def test_personal_request_defaults_today_without_inventing_rasi(calendar):
    bot=Orchestrator(calendar)
    state=ConversationState()
    first=bot.answer('What is my Rasi Palan?','en',state)
    assert first['status']=='clarification' and state.pending.missing==['rasi']
    assert state.pending.dates.start==TODAY
    result=bot.answer('Mesham',state=state)
    assert result['status']=='ok' and result['data']['day']['date']==TODAY
    assert result['data']['records'][0]['rasi_id']==1


def test_model_echoes_verified_rasi_only_for_same_intent_followup(calendar):
    state=ConversationState()
    calendar.answer('Mesham rasi palan today','en',state)
    bot,_=model_bot(calendar,proposal('rasi_palan',rasi='Mesham',kind='tomorrow',is_follow_up=True))
    result=bot.answer('Tomorrow?',state=state)
    assert result['status']=='ok'
    assert result['data']['day']['date']==date(2026,11,11)
    assert result['data']['records'][0]['rasi_id']==1
    bot,_=model_bot(calendar,proposal('rasi_palan',rasi='Mesham'))
    assert bot.answer('What is my Rasi Palan?','en',ConversationState())['status']=='clarification'


def test_next_year_uses_canonical_context_year(calendar):
    earlier=ChatService(calendar.repo,clock=lambda:date(2025,11,10))
    bot,_=model_bot(earlier,proposal('festival',kind='next_year',is_follow_up=True))
    state=ConversationState()
    earlier.answer('When is Pongal?','en',state)
    assert state.last_answer.date.year==2026
    result=bot.answer('What about next year?',state=state)
    assert result['status']=='ok' and result['data']['records'][0]['date']==PONGAL


def test_explicit_date_wins_over_festival_and_model_candidate(calendar):
    bot,_=model_bot(calendar,proposal('thithi','Pongal',kind='festival',resolved_date='2099-01-01'))
    result=bot.answer('What is the Tithi on Pongal 2026-11-11?','en',ConversationState())
    assert result['status']=='ok' and result['data']['day']['date']==date(2026,11,11)


def test_echoed_context_entity_keeps_historical_canonical_date(calendar):
    state=ConversationState()
    calendar.answer('When is Pongal in 2026?','en',state)
    target=state.last_answer.date
    assert target<TODAY
    outputs=[proposal('rasi_palan','Pongal',kind='previous_answer',is_follow_up=True),
             proposal('rasi_palan','Pongal',rasi='Mesham',is_follow_up=True)]
    bot,_=model_bot(calendar,lambda body:outputs.pop(0))
    first=bot.answer('What is the Rasi Palan that day?',state=state)
    assert first['status']=='clarification' and state.pending.dates.start==target
    found=bot.answer('Mesham',state=state)
    assert found['status']=='ok' and found['data']['day']['date']==target


def test_model_can_repeat_verified_pending_festival_without_last_answer(calendar):
    outputs=[proposal('rasi_palan','Pongal',kind='festival'),
             proposal('rasi_palan','Pongal',rasi='Mesham',is_follow_up=True)]
    bot,_=model_bot(calendar,lambda body:outputs.pop(0))
    state=ConversationState()
    bot.answer('Pongal day Rasi Palan','en',state)
    assert state.last_answer is None and state.pending.festival[0]=='PONGAL'
    found=bot.answer('Mesham',state=state)
    assert found['status']=='ok' and found['data']['day']['date']==PONGAL


@pytest.mark.parametrize('output',[
    'not json', '{"intent":"DROP TABLE"}',
    proposal('rasi_palan',confidence=.2),
    proposal('rasi_palan',sql='SELECT private'),
    proposal('rasi_palan',confidence=True),
    httpx.ReadTimeout('fixture timeout'),
])
def test_invalid_or_unavailable_model_does_not_guess(calendar,output):
    bot,_=model_bot(calendar,output)
    result=bot.answer('Could you make sense of my unspecified request?','en',ConversationState())
    assert result['status']=='clarification' and result['data']=={}
    assert result['diagnostics']['code']=='UNDERSTANDING_CLARIFICATION'
    state=ConversationState()
    tamil=bot.answer('புரியாத கேள்வி','ta',state)
    assert tamil['status']=='clarification' and tamil['detected_language']=='ta'
    assert tamil['response_language']=='ta' and state.preferred_language=='ta'


def test_provider_failure_uses_only_reliable_labelled_fallback(calendar):
    bot,_=model_bot(calendar,httpx.ReadTimeout('fixture timeout'))
    state=ConversationState()
    result=bot.answer('Pongal day rasi palan sollunga','tanglish',state)
    assert result['intent']=='rasi_palan' and state.pending.dates.start==PONGAL
    assert result['diagnostics']['understanding']['method']=='deterministic_fallback'
    ambiguous=bot.answer('Explain Pongal day Rasi Palan','en',ConversationState())
    assert ambiguous['status']=='clarification' and ambiguous['data']=={}


def test_reset_never_depends_on_model_output(calendar):
    def fail(body):
        pytest.fail('Reset must not call a model')
    bot,_=model_bot(calendar,fail)
    state=ConversationState()
    calendar.answer('When next Diwali?','en',state)
    state.knowledge_query='a previous private topic'
    assert bot.answer('reset conversation',state=state)['intent']=='reset'
    assert state.last_answer is None and state.last_query is None and state.knowledge_query is None


@pytest.mark.parametrize('output,query',[
    (proposal('rasi_palan','Pongal','Mesham',kind='festival'),'Pongal day Rasi Palan'),
    (proposal('rasi_palan','Pongal',kind='festival'),'Give me a prediction'),
    (proposal('festival','unknown festival',kind='festival'),'When unknown festival'),
    (proposal('weekday',kind='previous_answer',is_follow_up=True),'Which weekday is that?'),
    (proposal('rasi_palan','Pongal',kind='festival'),'Pongal or Diwali Rasi Palan'),
])
def test_unverified_entities_and_cross_session_reference_are_rejected(calendar,output,query):
    bot,_=model_bot(calendar,output)
    result=bot.answer(query,'en',ConversationState())
    assert result['status']=='clarification' and result['data']=={}


def test_missing_records_and_unsupported_astronomy_are_not_invented(calendar,monkeypatch):
    bot,_=model_bot(calendar,proposal('rasi_palan',rasi='Mesham',kind='today'))
    original=calendar.repo.rows
    monkeypatch.setattr(calendar.repo,'rows',lambda name,*args,**kwargs:[] if name=='rasi_palan' else original(name,*args,**kwargs))
    result=bot.answer('What is Mesham Rasi Palan today?','en',ConversationState())
    assert result['status']=='no_results' and result['data']['records']==[]
    bot,_=model_bot(calendar,proposal('astronomical_event_search'))
    result=bot.answer('When is the next full moon?','en',ConversationState())
    assert result['status']=='unavailable' and result['intent']=='astronomical_event_search'


def test_provider_factory_refuses_mock_and_prompt_is_bounded(calendar,monkeypatch):
    monkeypatch.setattr('calendar_chat.ai.entity_extractor.make_provider',lambda:DisabledProvider())
    with pytest.raises(ValueError):
        make_understanding()
    state=ConversationState()
    calendar.answer('When next Diwali?','en',state)
    messages=understanding_prompt('Pongal aniku enna rasipalan for me',state,'tanglish')
    assert len(json.dumps(messages,ensure_ascii=False).encode())+512<8192
    assert 'knowledge_query' not in json.loads(messages[-1]['content'])['context']


def test_resolver_rejects_multiple_festival_dates(calendar,monkeypatch):
    resolver=ContextResolver(calendar)
    row={'date':date(2027,1,15),'source_cell_id':1}
    monkeypatch.setattr(calendar.repo,'search_festivals',lambda *args:[row,{**row,'date':date(2027,1,16)}])
    monkeypatch.setattr(calendar.repo,'verify_festival_results',lambda *args:None)
    value=Understanding.model_validate(proposal('rasi_palan','Pongal',kind='festival'))
    # A year-scoped query must not arbitrarily choose among multiple occurrences.
    with pytest.raises(ResolutionError):
        resolver.resolve(value,'Pongal day Rasi Palan 2027')


def test_api_configured_understanding_and_session_reference_isolation(calendar,monkeypatch):
    outputs=[proposal('rasi_palan','Pongal',kind='festival'),
             proposal('rasi_palan',rasi='Mesham',is_follow_up=True),
             proposal('weekday',kind='previous_answer',is_follow_up=True)]
    bot,calls=model_bot(calendar,lambda body:outputs.pop(0))
    monkeypatch.setenv('UNDERSTANDING_ENABLED','true')
    monkeypatch.setattr('calendar_chat.ai.entity_extractor.make_understanding',lambda:bot.understanding)
    with TestClient(create_app(engine=calendar.repo.engine,clock=lambda:TODAY,rate_limit_requests=0)) as client:
        first=client.post('/api/chat',json={'message':'Pongal aniku enna rasipalan for me','language':'tanglish'})
        assert first.status_code==200
        assert first.json()['conversation']['pending']['date']=='2027-01-15'
        assert first.json()['conversation']['pending']['missing']==['rasi']
        followup=client.post('/api/chat',json={'message':'Mesham'})
        assert followup.status_code==200 and followup.json()['data']['day']['date']=='2027-01-15'
        client.cookies.clear()
        isolated=client.post('/api/chat',json={'message':'Which weekday is that?','language':'en'})
        assert isolated.json()['status']=='clarification' and isolated.json()['data']=={}
    assert len(calls)==3


@pytest.mark.parametrize('url',[
    'file:///private','http://user:private@host/v1','https://host/v1#fragment','http:///missing-host',
])
def test_understanding_endpoint_validation(monkeypatch,url):
    monkeypatch.setenv('LLM_BACKEND','vllm')
    monkeypatch.setenv('LLM_URL',url)
    with pytest.raises(ValueError):
        make_understanding()


def test_production_understanding_rejects_plaintext_by_default(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    monkeypatch.setenv('LLM_BACKEND','vllm')
    monkeypatch.setenv('LLM_URL','http://private-host/v1')
    monkeypatch.delenv('ALLOW_PRIVATE_MODEL_HTTP',raising=False)
    with pytest.raises(ValueError):
        make_understanding()
