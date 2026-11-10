"""SQS ingestion worker: python -m calendar_chat.worker."""
import logging
import os
import time

from calendar_db.settings import make_engine
from .operations import validate_deployment, configure_logging
from .rag.document_ingestion import DocumentService
from .rag.storage import make_storage
from .rag.jobs import make_jobs
from .rag.factory import configure_rag


def main():
    validate_deployment()
    configure_logging()
    jobs=make_jobs()
    if jobs is None:
        raise ValueError('Worker requires INGESTION_JOBS=sqs')
    engine=make_engine()
    retriever=None
    try:
        documents=DocumentService(engine,make_storage())
        if os.environ.get('RAG_ENABLED')=='true':
            retriever=configure_rag(documents)
        while True:
            try:
                jobs.once(documents)
            except Exception as error:
                logging.getLogger('calendar_chat.worker').error('ingestion_job_failed type=%s',type(error).__name__)
                time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        if retriever:
            for resource in (retriever.embeddings,retriever.vectors,retriever.reranker):
                if hasattr(resource,'close'):
                    resource.close()
        engine.dispose()


if __name__=='__main__':
    main()
