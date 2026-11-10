from datetime import date
import json

from fastapi.testclient import TestClient
from calendar_chat.api import create_app
from calendar_db.settings import make_engine


def test_chunked_body_limit_and_retry_after():
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    try:
        with TestClient(create_app(engine,clock=lambda:date(2026,10,23),rate_limit_requests=2)) as client:
            def chunks():
                yield b'{"message":"help"}'
                yield b' '*9000
            assert client.post('/api/chat',content=chunks(),headers={'Content-Type':'application/json'}).status_code==413
            assert client.post('/api/chat',json={'message':'help'}).status_code==200
            limited=client.post('/api/chat',json={'message':'help'})
            assert limited.status_code==429
            assert int(limited.headers['retry-after'])>0
    finally: engine.dispose()


def test_completed_context_preserves_festival_year_and_language():
    engine=make_engine('sqlite:///file:calendar.local.db?mode=ro&uri=true')
    try:
        with TestClient(create_app(engine,clock=lambda:date(2026,10,23))) as client:
            first=client.post('/api/chat',json={'message':'When is Diwali?'}).json()
            second=client.post('/api/chat',json={'message':'In 2025'}).json()
            translated=client.post('/api/chat',json={'message':'Tamil la sollu'}).json()
            assert first['data']['records'][0]['date']=='2026-11-08'
            assert second['data']['records'][0]['date']=='2025-10-20'
            assert translated['data']==second['data']
            assert translated['response_language']=='ta' and 'தீபாவளி' in translated['answer']
            assert translated['conversation']['pending'] is None
            assert translated['conversation']['last_intent']=='festival'
    finally: engine.dispose()
