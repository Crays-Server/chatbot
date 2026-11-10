import os
from .embeddings import HashEmbeddings, HTTPEmbeddings, CachedEmbeddings
from .vector_store import MemoryVectors, QdrantVectors
from .reranker import LexicalReranker, HTTPReranker
from .hybrid_search import Indexer, HybridSearch


def configure_rag(documents):
    production=os.environ.get('APP_ENV')=='production'
    url=os.environ.get('EMBEDDING_URL')
    if production and not url:
        raise ValueError('Production requires a real embedding endpoint')
    embeddings=HTTPEmbeddings(url,os.environ.get('EMBEDDING_MODEL','BAAI/bge-m3'),int(os.environ.get('EMBEDDING_DIMENSIONS','1024'))) if url else HashEmbeddings()
    if os.environ.get('REDIS_URL'):
        import redis
        embeddings=CachedEmbeddings(embeddings,redis.Redis.from_url(os.environ['REDIS_URL'],socket_timeout=2,socket_connect_timeout=2))
    qdrant_url=os.environ.get('QDRANT_URL')
    if production and not qdrant_url:
        raise ValueError('Production requires Qdrant')
    if qdrant_url:
        vectors=QdrantVectors(qdrant_url,os.environ.get('QDRANT_COLLECTION','omtc_knowledge'),embeddings.dimensions)
        vectors.ensure(create=not production)
    else:
        vectors=MemoryVectors(embeddings.dimensions)
    rerank_url=os.environ.get('RERANK_URL')
    if production and not rerank_url:
        raise ValueError('Production requires a measured reranker endpoint')
    reranker=HTTPReranker(rerank_url,os.environ.get('RERANK_MODEL','BAAI/bge-reranker-v2-m3')) if rerank_url else LexicalReranker()
    documents.indexer=Indexer(embeddings,vectors)
    return HybridSearch(documents,embeddings,vectors,reranker,float(os.environ.get('RETRIEVAL_THRESHOLD','.25')))
