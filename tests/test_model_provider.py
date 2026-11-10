import json
from types import SimpleNamespace
import httpx
import pytest

from calendar_chat.ai.model_provider import VLLMProvider, ModelUnavailable, make_provider, ExtractiveDevelopmentProvider
from calendar_chat.rag.knowledge import KnowledgeService
from calendar_chat.security import Identity


def test_provider_retries_bounded_and_records_usage():
    calls=[]
    def handle(request):
        calls.append(json.loads(request.content))
        if len(calls)==1:
            return httpx.Response(503)
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'{"claims":[]}'}}],
                                       'usage':{'prompt_tokens':100,'completion_tokens':10}})
    client=httpx.Client(transport=httpx.MockTransport(handle))
    provider=VLLMProvider('http://local/v1',client=client)
    result=provider.complete([{'role':'user','content':'evidence'}])
    assert len(calls)==2 and result.input_tokens==100 and result.output_tokens==10
    assert calls[0]['stream'] is False and calls[0]['max_tokens']==1024
    with pytest.raises(ModelUnavailable):
        provider.complete([{'role':'user','content':'x'*9000}])


def test_provider_timeout_invalid_response_and_production_guard(monkeypatch):
    def fail(request):
        raise httpx.ReadTimeout('test')
    provider=VLLMProvider('http://local/v1',client=httpx.Client(transport=httpx.MockTransport(fail)),retries=0)
    with pytest.raises(ModelUnavailable):
        provider.complete([{'role':'user','content':'test'}])
    monkeypatch.setenv('APP_ENV','production')
    monkeypatch.setenv('LLM_BACKEND','extractive')
    with pytest.raises(ValueError):
        make_provider()


def test_knowledge_no_evidence_never_calls_model():
    provider=SimpleNamespace(complete=lambda *args:pytest.fail('No evidence must not call inference'))
    retriever=SimpleNamespace(search=lambda *args:[])
    result=KnowledgeService(retriever,provider).answer('explain topic',{'response_language':'ta'},Identity('u','t',('User',)))
    assert result['status']=='no_results' and result['citations']==[]


def test_grounded_answer_citations_and_access_after_generation(tmp_path):
    from calendar_db.settings import make_engine
    from calendar_db.knowledge_schema import metadata
    from calendar_chat.rag.storage import LocalStorage
    from calendar_chat.rag.document_ingestion import DocumentService
    from calendar_chat.rag.embeddings import HashEmbeddings
    from calendar_chat.rag.vector_store import MemoryVectors
    from calendar_chat.rag.hybrid_search import Indexer, HybridSearch
    from calendar_chat.rag.reranker import LexicalReranker
    engine=make_engine('sqlite:///'+(tmp_path/'knowledge.db').as_posix())
    metadata.create_all(engine)
    embeddings=HashEmbeddings()
    vectors=MemoryVectors(embeddings.dimensions)
    documents=DocumentService(engine,LocalStorage(tmp_path/'objects'),Indexer(embeddings,vectors))
    user=Identity('writer','tenant',('Editor',))
    row=documents.upload(b'Tamil literature has a classical tradition.','text/plain','Tamil literature','publisher',user)
    assert documents.process(row['id'])
    search=HybridSearch(documents,embeddings,vectors,LexicalReranker())
    provider=ExtractiveDevelopmentProvider()
    service=KnowledgeService(search,provider)
    try:
        result=service.answer('Tamil literature',{'response_language':'ta'},user)
        assert result['status']=='ok' and result['citations'][0]['title']=='Tamil literature'
        assert result['diagnostics']['quote_language']=='source_original'
        assert 'Tamil literature has a classical tradition.' in result['answer']
        def delete_during_generation(messages):
            completion=provider.complete(messages)
            documents.delete(row['id'],user)
            return completion
        raced=KnowledgeService(search,SimpleNamespace(complete=delete_during_generation)).answer('Tamil literature',{'response_language':'en'},user)
        assert raced['status']=='unavailable' and raced['citations']==[]
    finally:
        engine.dispose()
