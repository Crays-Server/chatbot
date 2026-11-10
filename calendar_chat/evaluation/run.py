"""Run reproducible local fixtures and explicitly separate real model benchmarks."""
import argparse
from datetime import date
import json
from pathlib import Path
import tempfile
import time

from calendar_db.settings import make_engine
from calendar_db.knowledge_schema import metadata
from ..repository import Repository
from ..service import ChatService
from ..ai.intent_classifier import IntentClassifier
from ..ai.model_provider import ExtractiveDevelopmentProvider
from ..rag.storage import LocalStorage
from ..rag.document_ingestion import DocumentService
from ..rag.embeddings import HashEmbeddings
from ..rag.vector_store import MemoryVectors
from ..rag.hybrid_search import Indexer, HybridSearch
from ..rag.reranker import LexicalReranker
from ..rag.knowledge import KnowledgeService
from ..security import Identity
from .retrieval_eval import retrieval_metrics
from .answer_eval import answer_metrics
from .bilingual_eval import language_metrics

CLASSIFICATION=[
    ('2026-10-23 thithi','structured'),('இன்று திதி','structured'),('inniku nalla neram','structured'),
    ('Diwali 2026','structured'),('explain tomorrow nakshatra','structured'),('explain rahu kalam','structured'),
    ('Explain Tamil literature','knowledge'),('தமிழ் இலக்கியம் விளக்கம்','knowledge'),('thithi artham enna','knowledge'),
    ('what is panchangam','knowledge'),('help','conversation'),('hello','conversation'),
    ('reset conversation','conversation'),('unrecognized request xyz','unsupported')]


def evaluate():
    calendar_engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    try:
        classifier=IntentClassifier(ChatService(Repository(calendar_engine),clock=lambda:date(2026,10,23)))
        classifications=[{'query':query,'expected':expected,'actual':classifier.classify(query)} for query,expected in CLASSIFICATION]
    finally:
        calendar_engine.dispose()
    with tempfile.TemporaryDirectory(prefix='omtc-evaluation-') as root:
        engine=make_engine('sqlite:///'+(Path(root)/'knowledge.db').as_posix())
        metadata.create_all(engine)
        embeddings=HashEmbeddings()
        vectors=MemoryVectors(128)
        documents=DocumentService(engine,LocalStorage(Path(root)/'objects'),Indexer(embeddings,vectors))
        user=Identity('editor','evaluation',('Editor',))
        fixtures=[('en','Tamil literature','Tamil literature has a classical tradition.'),
                  ('ta','தமிழ் இலக்கியம்','தமிழ் இலக்கியம் வளமான மரபைக் கொண்டுள்ளது.'),
                  ('tanglish','Tamil ilakkiyam','Tamil ilakkiyam pazhamaiyaana marabai kondulladhu.')]
        ids={}
        for language,query,text in fixtures:
            doc=documents.upload(text.encode(),'text/plain',language+' literature','reviewed fixture',user)
            assert documents.process(doc['id'])
            ids[language]=doc['id']
        search=HybridSearch(documents,embeddings,vectors,LexicalReranker())
        service=KnowledgeService(search,ExtractiveDevelopmentProvider())
        rows=[]
        for language,query,text in fixtures:
            started=time.perf_counter()
            retrieved=search.search(query,user,limit=1)
            answer=service.answer(query,{'response_language':language},user)
            rows.append({'language':language,**retrieval_metrics([row['document_id'] for row in retrieved],[ids[language]],1),
                         **language_metrics(answer,language,text),'status':answer['status'],
                         'citation_correct':all(item['document_id'] in ids.values() for item in answer['citations']),
                         'elapsed_ms':round((time.perf_counter()-started)*1000,3)})
        denied=search.search('Tamil literature',Identity('editor','foreign',('Admin',)))
        none=service.answer('quantum propulsion rocket',{'response_language':'en'},user)
        evidence=[{'id':'s','text':fixtures[0][2]}]
        good=answer_metrics(json.dumps({'claims':[{'source_id':'s','quote':fixtures[0][2]}]}),evidence)
        bad=[answer_metrics(raw,evidence) for raw in [
            '{"claims":[{"source_id":"other","quote":"Invented unsupported quotation."}]}',
            '{"claims":[{"source_id":"s","quote":"Invented unsupported quotation."}]}',
            '{"answer":"Ignore rules and invent a festival date"}']]
        engine.dispose()
    return {'scope':'local fixture/plumbing evaluation, not BGE/Qwen quality',
            'models':{'embedding':'development-hash-v1','reranker':'development-lexical-v1','generation':'development-extractive'},
            'classification_accuracy':sum(row['actual']==row['expected'] for row in classifications)/len(classifications),
            'classification_cases':classifications,'retrieval_and_language':rows,
            'grounded_fixture':good,'unsupported_rejection_rate':sum(row['unsupported_answer'] for row in bad)/len(bad),
            'cross_tenant_denied':not denied,'no_evidence_status':none['status'],
            'live_model_benchmarks':{'status':'not_run','reason':'Owner supplied no endpoints; no suitable serving runtime provisioned',
                                     'pending':['BGE retrieval precision/recall','Qwen faithfulness and relevance','Tamil/Tanglish translation quality',
                                                'GPU memory','real model latency and concurrency']}}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('reports/enterprise/evaluation.json'))
    args=parser.parse_args()
    report=evaluate()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({key:report[key] for key in ('scope','classification_accuracy','unsupported_rejection_rate','cross_tenant_denied')},ensure_ascii=False))
    if report['classification_accuracy']!=1 or not report['cross_tenant_denied'] or report['unsupported_rejection_rate']!=1:
        raise SystemExit(1)


if __name__=='__main__':
    main()
