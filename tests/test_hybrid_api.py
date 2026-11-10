import json
from datetime import date

from fastapi.testclient import TestClient
import pytest

from calendar_db.settings import make_engine
from calendar_db.knowledge_schema import metadata
from calendar_chat.api import create_app
from calendar_chat.security import Identity, identity, browser_auth_config, Authenticator
from calendar_chat.rag.storage import LocalStorage
from calendar_chat.rag.document_ingestion import DocumentService
from calendar_chat.rag.embeddings import HashEmbeddings
from calendar_chat.rag.vector_store import MemoryVectors
from calendar_chat.rag.hybrid_search import HybridSearch, Indexer
from calendar_chat.rag.reranker import LexicalReranker
from calendar_chat.rag.knowledge import KnowledgeService
from calendar_chat.ai.model_provider import ExtractiveDevelopmentProvider
from calendar_chat.ai.answer_validator import validate_answer
from calendar_chat.sessions import encode, decode
from calendar_chat.conversation import ConversationState


def test_multilingual_private_knowledge_followups_and_calendar_boundary(tmp_path):
    engine=make_engine('sqlite:///'+(tmp_path/'docs.db').as_posix())
    metadata.create_all(engine)
    embeddings=HashEmbeddings()
    vectors=MemoryVectors(128)
    documents=DocumentService(engine,LocalStorage(tmp_path/'sources'),Indexer(embeddings,vectors))
    user=Identity('editor','org',('Editor',))
    source='தமிழ் இலக்கியம் வளமான மரபைக் கொண்டுள்ளது. Tamil literature has a classical tradition.'
    row=documents.upload(source.encode(),'text/plain','Literature','publisher',user)
    assert documents.process(row['id'])
    calendar=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    app=create_app(calendar,clock=lambda:date(2026,10,23))
    app.dependency_overrides[identity]=lambda:user
    try:
        with TestClient(app) as client:
            app.state.orchestrator.enabled=True
            app.state.orchestrator.knowledge=KnowledgeService(HybridSearch(documents,embeddings,vectors,LexicalReranker()),ExtractiveDevelopmentProvider())
            for query,language in [('Explain Tamil literature','en'),('தமிழ் இலக்கியம் விளக்கம்','ta'),('Tamil literature artham','tanglish')]:
                result=client.post('/api/chat',json={'message':query,'language':language}).json()
                assert result['status']=='ok' and result['response_language']==language
                assert result['citations'][0]['document_id']==row['id']
                assert source in result['answer']
            followed=client.post('/api/chat',json={'message':'Tamil la sollu'}).json()
            assert followed['status']=='ok' and followed['response_language']=='ta'
            structured=client.post('/api/chat',json={'message':'2026-10-23 thithi'}).json()
            assert structured['intent']=='thithi' and structured['citations']==[]
            reset=client.post('/api/chat',json={'message':'reset conversation'}).json()
            assert reset['intent']=='reset'
            app.dependency_overrides[identity]=lambda:Identity('editor','other-org',('Admin',))
            denied=client.post('/api/chat',json={'message':'Explain Tamil literature'}).json()
            assert denied['status']=='no_results' and denied['citations']==[]
    finally:
        engine.dispose()
        calendar.dispose()


def test_knowledge_context_serialization_and_spelled_calendar_occurrence():
    state=ConversationState(knowledge_query='Explain Tamil literature')
    assert decode(encode(state))==state
    source={'id':'s','text':'Diwali falls on November eighth.'}
    with pytest.raises(ValueError):
        validate_answer(json.dumps({'claims':[{'source_id':'s','quote':source['text']}]}),[source])


def test_browser_auth_configuration_no_secrets(monkeypatch):
    monkeypatch.setenv('AUTH_AUTHORIZATION_URL','https://issuer.example/authorize')
    monkeypatch.setenv('AUTH_TOKEN_URL','https://issuer.example/token')
    monkeypatch.setenv('AUTH_CLIENT_ID','public-client')
    config=browser_auth_config(Authenticator('public'))
    assert config['client_id']=='public-client' and not config['enabled']
    assert not any('secret' in key for key in config)
    monkeypatch.setenv('APP_ENV','production')
    monkeypatch.setenv('AUTH_TOKEN_URL','http://remote.example/token')
    with pytest.raises(ValueError):
        browser_auth_config(Authenticator('public'))


@pytest.mark.parametrize('url',['https://user:private@issuer.example/token','https://issuer.example/token#fragment'])
def test_oauth_config_rejects_credential_urls(monkeypatch,url):
    monkeypatch.setenv('AUTH_TOKEN_URL',url)
    with pytest.raises(ValueError):
        browser_auth_config(Authenticator('public'))
