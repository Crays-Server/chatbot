import json
import logging
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from calendar_chat.api import create_app
from calendar_chat.operations import validate_deployment, JSONFormatter
from calendar_chat.security import Identity, identity
from calendar_db.settings import make_engine
from scripts.estimate_cost import estimate


def test_health_headers_metrics_and_backend_readiness_failure():
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    app=create_app(engine,rate_limit_requests=1)
    app.dependency_overrides[identity]=lambda:Identity('admin','org',('Admin',))
    try:
        with TestClient(app) as client:
            assert client.get('/healthz').json()['status']=='alive'
            assert client.get('/readyz').status_code==200
            assert client.get('/readyz/knowledge').status_code==503
            assert 'content-security-policy' in client.get('/').headers
            assert client.post('/api/chat',json={'message':'help'}).status_code==200
            limited=client.post('/api/chat',json={'message':'help'})
            assert limited.status_code==429
            assert limited.headers['x-content-type-options']=='nosniff'
            assert limited.headers['cache-control']=='no-store'
            assert len(limited.headers['x-request-id'])==32
            metrics=client.get('/api/admin/metrics').json()['requests']
            assert any(row['route']=='/api/chat' and row['requests']==1 for row in metrics)
            app.dependency_overrides[identity]=lambda:Identity('admin','other-org',('Admin',))
            assert client.get('/api/admin/metrics').json()['requests']==[]
            app.dependency_overrides[identity]=lambda:Identity()
            assert client.get('/api/admin/metrics').status_code==401
            original=app.state.chat.repo.engine
            app.state.chat.repo.engine=SimpleNamespace(connect=lambda:(_ for _ in ()).throw(RuntimeError('private')))
            assert client.get('/readyz').status_code==503
            app.state.chat.repo.engine=original
    finally:
        engine.dispose()


def test_production_enterprise_rejects_insecure_defaults(monkeypatch):
    monkeypatch.setenv('APP_ENV','production')
    monkeypatch.setenv('ENTERPRISE_MODE','true')
    with pytest.raises(ValueError):
        validate_deployment()
    config={'AUTH_MODE':'oidc','SESSION_BACKEND':'redis','RATE_LIMIT_BACKEND':'redis','DOCUMENT_STORAGE':'s3',
            'INGESTION_JOBS':'sqs','ALLOWED_HOSTS':'calendar.example','REDIS_URL':'rediss://cache.example:6379/0',
            'DATABASE_URL':'postgresql+psycopg://db.example/calendar?sslmode=verify-full'}
    for key,value in config.items():
        monkeypatch.setenv(key,value)
    validate_deployment()
    monkeypatch.setenv('ALLOWED_HOSTS','*')
    with pytest.raises(ValueError):
        validate_deployment()


def test_json_formatter_and_budget_sensitivity_are_explicit():
    record=logging.LogRecord('calendar_chat',logging.INFO,'',0,'safe operational event',(),None)
    assert json.loads(JSONFormatter().format(record))['message']=='safe operational event'
    config=json.loads(Path('deploy/aws/cost-assumptions.json').read_text())
    report=estimate(config)
    assert report['cpu_foundation_allowance_inr']<config['monthly_budget']
    assert not report['continuous_gpu_scenario_within_budget']
    assert report['production_cost_validated'] is False


def test_cognito_template_does_not_emit_tenant_claim_without_assignment():
    template=json.loads(Path('deploy/aws/cloudformation.json').read_text())
    namespace={}
    exec(template['Resources']['TenantClaims']['Properties']['Code']['ZipFile'],namespace)
    with pytest.raises(ValueError):
        namespace['handler']({'request':{'userAttributes':{}}},None)
    result=namespace['handler']({'request':{'userAttributes':{'custom:tenant_id':'org'}}},None)
    assert result['response']['claimsAndScopeOverrideDetails']['accessTokenGeneration']['claimsToAddOrOverride']['tenant_id']=='org'
