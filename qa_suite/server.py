"""Loopback QA server: SAME app factory, read-only snapshot, request-local clock."""
import os
from contextvars import ContextVar
from datetime import date
from calendar_chat.api import create_app
from calendar_db.settings import make_engine

clock = ContextVar('qa_date',default=date(2026,10,23))
path = os.environ['OMTC_QA_DATABASE'].replace('\\','/')
engine = make_engine('sqlite:///file:'+path+'?mode=ro&uri=true')
# New infrastructure controls, when available, are tested separately in isolated
# apps. The functional corpus must not be mistaken for an IP-rate-limit test.
import inspect
options = {'rate_limit_requests':0} if 'rate_limit_requests' in inspect.signature(create_app).parameters else {}
app = create_app(engine,clock=clock.get,**options)


@app.middleware('http')
async def fixed_clock(request,call_next):
    token = clock.set(date.fromisoformat(request.headers.get('X-OMTC-QA-Date','2026-10-23')))
    try:
        return await call_next(request)
    finally:
        clock.reset(token)
