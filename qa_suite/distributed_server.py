"""Loopback-only QA entry point; worker identity is never added by production API."""
import os
from calendar_chat.api import create_app

if os.environ.get('OMTC_DISTRIBUTED_QA')!='1':
    raise RuntimeError('QA entry point requires explicit test configuration')

app=create_app()


@app.middleware('http')
async def worker_marker(request,call_next):
    response=await call_next(request)
    response.headers['X-QA-Worker']=str(os.getpid())
    return response
