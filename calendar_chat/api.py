"""FastAPI integration over the existing database; synchronous SQL runs in workers."""
from __future__ import annotations

import logging
import os
import time
import unicodedata
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Callable, Literal

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError

from calendar_db.settings import make_engine
from .language import language_for, local_today
from .repository import Repository, SourceReconciliationError
from .conversation import SessionStore, SessionCapacityError
from .service import ChatService
from .limits import ChatLimits
from .sessions import make_sessions
from .security import Authenticator, Identity, identity, browser_auth_config
from .ai.orchestrator import Orchestrator
from .rag.api import router as document_router

STATIC = Path(__file__).parent/'static'
LOG = logging.getLogger(__name__)


class UTF8JSONResponse(JSONResponse):
    media_type = 'application/json; charset=utf-8'


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    message: str = Field(min_length=1,max_length=1000)
    language: Literal['auto','ta','tanglish','en'] = 'auto'

    @field_validator('message')
    @classmethod
    def nonblank(cls,value):
        if not any(not c.isspace() and unicodedata.category(c) not in ('Cf','Cc') for c in value):
            raise ValueError('message must contain a question')
        return value


class ChatResponse(BaseModel):
    answer: str
    status: str
    intent: str | None
    detected_language: str
    response_language: str
    original_query: str
    normalized_query: str
    data: dict
    display: list[dict]
    diagnostics: dict
    conversation: dict = Field(default_factory=dict)
    citations: list[dict] = Field(default_factory=list)


def create_app(engine=None, clock: Callable[[],date] = local_today, rate_limit_requests: int | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        active_engine = engine or make_engine()
        try:
            app.state.chat = ChatService(Repository(active_engine),clock=clock)
            app.state.sessions = make_sessions()
            app.state.auth = Authenticator()
            app.state.browser_auth = browser_auth_config(app.state.auth)
            app.state.orchestrator = Orchestrator(app.state.chat)
            app.state.documents = None
            app.state.jobs = None
            app.state.retriever = None
            if os.environ.get('DOCUMENTS_ENABLED','false') == 'true':
                from .rag.document_ingestion import DocumentService
                from .rag.storage import make_storage
                from .rag.jobs import make_jobs
                app.state.documents = DocumentService(active_engine,make_storage())
                app.state.jobs = make_jobs()
                if os.environ.get('RAG_ENABLED','false') == 'true':
                    from .rag.factory import configure_rag
                    app.state.retriever = configure_rag(app.state.documents)
                    from .ai.model_provider import make_provider
                    from .rag.knowledge import KnowledgeService
                    app.state.orchestrator.knowledge = KnowledgeService(app.state.retriever,make_provider())
            yield
        finally:
            retriever = getattr(app.state,'retriever',None)
            if retriever:
                for resource in (retriever.embeddings,retriever.vectors,retriever.reranker):
                    if hasattr(resource,'close'):
                        resource.close()
                provider=app.state.orchestrator.knowledge.provider
                if hasattr(provider,'close'):
                    provider.close()
            if hasattr(getattr(app.state, 'sessions', None), 'close'):
                app.state.sessions.close()
            if engine is None:
                active_engine.dispose()

    app = FastAPI(title='Om Tamil Calendar',version='1.0.0',lifespan=lifespan,default_response_class=UTF8JSONResponse)

    @app.middleware('http')
    async def security_and_audit(request: Request, call_next):
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            LOG.error('unhandled_request method=%s', request.method)
            raise
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'DENY')
        response.headers.setdefault('Referrer-Policy', 'no-referrer')
        response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        if os.environ.get('APP_ENV') == 'production':
            response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
        LOG.info('request method=%s path=%s status=%s duration_ms=%s', request.method, request.url.path, response.status_code, elapsed_ms)
        return response

    app.add_middleware(ChatLimits,requests=int(os.environ.get('CHAT_RATE_LIMIT','120')) if rate_limit_requests is None else rate_limit_requests)
    app.mount('/static',StaticFiles(directory=STATIC),name='static')
    app.include_router(document_router)

    @app.get('/',include_in_schema=False)
    def home():
        return FileResponse(STATIC/'index.html',media_type='text/html; charset=utf-8')

    @app.get('/api/auth/config')
    def auth_config():
        return app.state.browser_auth

    @app.get('/api/me')
    def me(user: Identity = Depends(identity)):
        return {'authenticated':bool(user.tenant),'subject':user.subject,'tenant':user.tenant,'roles':user.roles}

    @app.post('/api/auth/logout')
    def logout(response:Response):
        response.delete_cookie('om_calendar_session',path='/api/chat')
        return {'status':'signed_out'}

    @app.post('/api/chat',response_model=ChatResponse)
    def chat(request: ChatRequest, http_request: Request, http_response: Response, user: Identity = Depends(identity)):
        state = None
        try:
            with app.state.sessions.session(http_request.cookies.get('om_calendar_session'), owner=user.scope) as (token,state):
                result = app.state.orchestrator.answer(request.message,request.language,state,user)
                if result.get('diagnostics',{}).get('code') in ('MODEL_UNAVAILABLE','KNOWLEDGE_UNAVAILABLE'):
                    http_response.status_code = 503
                http_response.set_cookie('om_calendar_session',token,max_age=1800,httponly=True,
                    secure=os.environ.get('APP_ENV')=='production',samesite='strict',path='/api/chat')
                return result
        except Exception as error:
            LOG.error('calendar_query_failed type=%s', type(error).__name__)
            language = language_for(request.message,request.language)
            response_language = state.preferred_language if state and state.preferred_language else language.response
            return UTF8JSONResponse(status_code=503,content=dict(
                answer=app.state.chat.terms.label('service_unavailable',response_language),status='unavailable',intent=None,
                detected_language=language.detected,response_language=response_language,
                original_query=request.message,normalized_query=language.normalized,data={},display=[],diagnostics={
                    'code':error.code if isinstance(error,SourceReconciliationError) else 'SESSION_CAPACITY' if isinstance(error,SessionCapacityError) else 'DATABASE_UNAVAILABLE' if isinstance(error,SQLAlchemyError) else 'BACKEND_UNAVAILABLE'}))

    return app


app = create_app()
