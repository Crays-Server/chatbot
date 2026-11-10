import json
import os
import uuid
import httpx
import pytest
import sqlalchemy as sa

from calendar_db.settings import make_engine
from calendar_db.knowledge_schema import metadata
from calendar_chat.rag.document_ingestion import DocumentService
from calendar_chat.rag.storage import LocalStorage
from calendar_chat.rag.embeddings import HashEmbeddings, HTTPEmbeddings
from calendar_chat.rag.vector_store import MemoryVectors, QdrantVectors
from calendar_chat.rag.hybrid_search import HybridSearch, Indexer
from calendar_chat.rag.reranker import LexicalReranker, HTTPReranker
from calendar_chat.security import Identity


@pytest.fixture(params=['memory','qdrant'])
def retrieval(tmp_path,request):
    engine=make_engine('sqlite:///'+(tmp_path/'retrieval.db').as_posix())
    metadata.create_all(engine)
    embeddings=HashEmbeddings()
    vectors=MemoryVectors(embeddings.dimensions)
    if request.param=='qdrant':
        url=os.environ.get('OMTC_QDRANT_TEST_URL')
        if not url:
            engine.dispose()
            pytest.skip('Live Qdrant URL required')
        vectors=QdrantVectors(url,'omtc_test_'+uuid.uuid4().hex,embeddings.dimensions)
        vectors.ensure(create=True)
    documents=DocumentService(engine,LocalStorage(tmp_path/'objects'),Indexer(embeddings,vectors))
    yield documents,HybridSearch(documents,embeddings,vectors,LexicalReranker())
    if isinstance(vectors,QdrantVectors):
        response=vectors.client.delete(vectors.path)
        response.raise_for_status()
        vectors.close()
    engine.dispose()


def test_hybrid_retrieval_filters_tenants_acl_and_deletion(retrieval):
    documents,search=retrieval
    owner=Identity('writer','tenant1',('Editor',))
    reader=Identity('reader','tenant1',('User',))
    outsider=Identity('writer','tenant2',('Admin',))
    private=documents.upload(b'Confidential manuscript details remain private.','text/plain','Private','',owner)
    public=documents.upload('தமிழ் இலக்கிய மரபு. Tamil literature has a classical tradition.'.encode(),'text/plain','Literature','publisher',owner,allowed_roles=['User'])
    assert documents.process(private['id']) and documents.process(public['id'])
    assert documents.get(public['id'],reader)['status']=='READY'
    results=search.search('Tamil literature',reader)
    assert results and results[0]['document_id']==public['id']
    assert results[0]['title']=='Literature' and results[0]['section']=='Article'
    assert not search.search('confidential manuscript',reader)
    assert not search.search('Tamil literature',outsider)
    documents.delete(public['id'],owner)
    assert not search.search('Tamil literature',reader)


def test_embedding_and_reranker_http_contracts():
    def handle(request):
        payload=json.loads(request.content)
        if request.url.path.endswith('embeddings'):
            assert payload['model']=='BAAI/bge-m3'
            return httpx.Response(200,json={'data':[{'index':0,'embedding':[1.0,0.0]}]})
        return httpx.Response(200,json={'results':[{'index':0,'relevance_score':.9}]})
    client=httpx.Client(transport=httpx.MockTransport(handle))
    assert HTTPEmbeddings('http://local/v1',dimensions=2,client=client).embed(['evidence'])==[[1,0]]
    result=HTTPReranker('http://local/rerank',client=client).rank('query',[{'text':'evidence'}])
    assert result[0]['confidence']==.9
    bad=httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'data':[{'index':0,'embedding':[1]}]})))
    with pytest.raises(ValueError):
        HTTPEmbeddings('http://local/v1',dimensions=2,client=bad).embed(['evidence'])
