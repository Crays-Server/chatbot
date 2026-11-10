"""Deployment guards, safe request telemetry and health probes."""
from collections import Counter
from datetime import datetime, timezone
import json
import logging
import os
import threading
import time
from urllib.parse import urlparse
import uuid

import sqlalchemy as sa
from starlette.responses import JSONResponse


def validate_deployment():
    enabled=lambda key:os.environ.get(key,'false')=='true'
    if enabled('RAG_ENABLED') and not enabled('DOCUMENTS_ENABLED'):
        raise ValueError('RAG_ENABLED requires DOCUMENTS_ENABLED')
    enterprise=enabled('ENTERPRISE_MODE') or enabled('DOCUMENTS_ENABLED') or enabled('RAG_ENABLED')
    if os.environ.get('APP_ENV')!='production' or not enterprise:
        return
    required={'AUTH_MODE':'oidc','SESSION_BACKEND':'redis','RATE_LIMIT_BACKEND':'redis',
              'DOCUMENT_STORAGE':'s3','INGESTION_JOBS':'sqs'}
    if any(os.environ.get(key)!=value for key,value in required.items()):
        raise ValueError('Production enterprise identity/state/storage/job settings are required')
    hosts=os.environ.get('ALLOWED_HOSTS','')
    if not hosts or '*' in hosts:
        raise ValueError('Production enterprise requires explicit ALLOWED_HOSTS')
    if not os.environ.get('REDIS_URL','').startswith('rediss://'):
        raise ValueError('Production enterprise requires TLS Redis')
    url=sa.engine.make_url(os.environ['DATABASE_URL'])
    if url.query.get('sslmode')!='verify-full':
        raise ValueError('Production enterprise requires verified PostgreSQL TLS')
    if enabled('RAG_ENABLED'):
        if os.environ.get('LLM_BACKEND')!='vllm':
            raise ValueError('Production RAG requires a real model provider')
        for key in ('LLM_URL','EMBEDDING_URL','RERANK_URL','QDRANT_URL'):
            if not os.environ.get(key):
                raise ValueError('Production model/vector endpoints are required')
            if urlparse(os.environ[key]).scheme!='https' and os.environ.get('ALLOW_PRIVATE_MODEL_HTTP')!='true':
                raise ValueError('Use HTTPS model/vector endpoints or explicitly authorize private-network HTTP')


class JSONFormatter(logging.Formatter):
    def format(self,record):
        message=record.getMessage()
        try:
            parsed=json.loads(message)
            if isinstance(parsed,dict):
                return message
        except (ValueError,TypeError):
            pass
        return json.dumps({'time':datetime.now(timezone.utc).isoformat(),'level':record.levelname,
                           'logger':record.name,'message':message},ensure_ascii=False)


def configure_logging():
    if os.environ.get('JSON_LOGS')!='true':
        return
    logger=logging.getLogger('calendar_chat')
    if not any(getattr(handler,'omtc_json',False) for handler in logger.handlers):
        handler=logging.StreamHandler()
        handler.omtc_json=True
        handler.setFormatter(JSONFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate=False


class Metrics:
    def __init__(self):
        self.counts=Counter()
        self.latency=Counter()
        self.lock=threading.Lock()

    def record(self,tenant,route,status,elapsed):
        with self.lock:
            if len(self.counts)>10000:
                self.counts.clear()
                self.latency.clear()
            key=(tenant,route,status)
            self.counts[key]+=1
            self.latency[key]+=elapsed

    def snapshot(self,tenant):
        with self.lock:
            return [{'route':route,'status':status,'requests':count,'latency_ms_total':round(self.latency[(owner,route,status)],2)}
                    for (owner,route,status),count in self.counts.items() if owner==tenant]


class Observability:
    def __init__(self,app,metrics):
        self.app,self.metrics=app,metrics

    async def __call__(self,scope,receive,send):
        if scope['type']!='http':
            return await self.app(scope,receive,send)
        started=time.perf_counter()
        request_id=uuid.uuid4().hex
        scope.setdefault('state',{})['request_id']=request_id
        status=500
        response_started=False
        body_finished=False
        async def observed(message):
            nonlocal status,response_started,body_finished
            if message['type']=='http.response.start':
                response_started=True
                status=message['status']
                headers=list(message.get('headers',[]))
                extras={'x-request-id':request_id,'x-content-type-options':'nosniff','x-frame-options':'DENY',
                        'referrer-policy':'no-referrer','permissions-policy':'camera=(), microphone=(), geolocation=()',
                        'cache-control':'no-store'}
                if os.environ.get('APP_ENV')=='production':
                    extras['strict-transport-security']='max-age=31536000; includeSubDomains'
                if scope['path']=='/':
                    parsed=urlparse(os.environ.get('AUTH_TOKEN_URL',''))
                    allowed_origin=parsed.scheme=='https' or (os.environ.get('APP_ENV')!='production' and parsed.scheme=='http' and parsed.hostname in ('127.0.0.1','localhost'))
                    origin=parsed.scheme+'://'+parsed.netloc if allowed_origin else ''
                    extras['content-security-policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' "+origin+"; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
                names={name.lower() for name,_ in headers}
                headers.extend((name.encode(),value.encode()) for name,value in extras.items() if name.encode() not in names)
                message={**message,'headers':headers}
            if message['type']=='http.response.body' and not message.get('more_body',False):
                body_finished=True
            await send(message)
        try:
            return await self.app(scope,receive,observed)
        except Exception as error:
            logging.getLogger('calendar_chat.requests').error('request_failed type=%s',type(error).__name__)
            if not response_started:
                await JSONResponse({'detail':'Service unavailable'},status_code=503)(scope,receive,observed)
            elif not body_finished:
                await send({'type':'http.response.body','body':b'','more_body':False})
        finally:
            elapsed=round((time.perf_counter()-started)*1000,2)
            route=getattr(scope.get('route'),'path','unmatched')
            user=scope.get('state',{}).get('identity')
            tenant=user.tenant if user else ''
            self.metrics.record(tenant,route,status,elapsed)
            event={'_aws':{'Timestamp':int(time.time()*1000),'CloudWatchMetrics':[{'Namespace':'OmTamilCalendar',
                'Dimensions':[['Service','Route']],'Metrics':[{'Name':'RequestCount','Unit':'Count'},{'Name':'LatencyMs','Unit':'Milliseconds'},{'Name':'ErrorCount','Unit':'Count'}]}]},
                'Service':'api','Route':route,'RequestCount':1,'LatencyMs':elapsed,'ErrorCount':int(status>=500),'Status':status,'RequestId':request_id}
            logging.getLogger('calendar_chat.requests').info(json.dumps(event))


def readiness(app):
    components={}
    try:
        with app.state.chat.repo.engine.connect() as connection:
            components['database']=connection.scalar(sa.text('SELECT 1'))==1
            if app.state.documents:
                from calendar_db.knowledge_schema import documents
                connection.execute(sa.select(documents.c.id).limit(1))
                components['document_schema']=True
    except Exception:
        components['database']=False
    sessions=app.state.sessions
    if hasattr(sessions,'client'):
        try:
            components['sessions']=bool(sessions.client.ping())
        except Exception:
            components['sessions']=False
    if os.environ.get('RATE_LIMIT_BACKEND')=='redis' and not hasattr(sessions,'client'):
        import redis
        client=redis.Redis.from_url(os.environ['REDIS_URL'],socket_timeout=2,socket_connect_timeout=2)
        try:
            components['rate_limit']=bool(client.ping())
        except Exception:
            components['rate_limit']=False
        finally:
            client.close()
    if app.state.retriever:
        vectors=app.state.retriever.vectors
        try:
            if hasattr(vectors,'ensure'):
                vectors.ensure(create=False)
            components['vectors']=True
        except Exception:
            components['vectors']=False
        from .ai.model_provider import VLLMProvider, DisabledProvider
        provider=app.state.orchestrator.knowledge.provider
        components['generation_configured']=not isinstance(provider,DisabledProvider)
        if isinstance(provider,VLLMProvider):
            try:
                response=provider.client.get(provider.url.removesuffix('/chat/completions')+'/models',timeout=2)
                response.raise_for_status()
                components['generation_endpoint']=any(row.get('id')==provider.model for row in response.json()['data'])
            except Exception:
                components['generation_endpoint']=False
    core=all(value for key,value in components.items() if key in ('database','sessions','rate_limit'))
    return {'ready':core,'knowledge_ready':all(components.values()) if app.state.retriever else None,
            'components':components,'inference_quality':'not_certified'}
