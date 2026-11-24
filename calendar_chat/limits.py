"""Bounded ASGI request size and per-client fixed-window request limits."""
import math
import threading
import time
import os
import hashlib
from starlette.responses import JSONResponse


class ChatLimits:
    def __init__(self,app,max_bytes=8192,requests=120,window_seconds=60,max_clients=10000):
        self.app=app; self.max_bytes=max_bytes; self.requests=requests
        self.window=window_seconds; self.maximum=max_clients
        self.clients={}; self.lock=threading.Lock()
        self.redis = None
        backend = os.environ.get('RATE_LIMIT_BACKEND', 'memory')
        if backend not in ('memory', 'redis'):
            raise ValueError('Unknown RATE_LIMIT_BACKEND')
        if backend == 'redis':
            from redis.asyncio import Redis
            self.redis = Redis.from_url(os.environ['REDIS_URL'], socket_timeout=2, socket_connect_timeout=2)

    async def __call__(self,scope,receive,send):
        if scope['type']=='lifespan' and self.redis is not None:
            async def lifespan_send(message):
                if message['type']=='lifespan.shutdown.complete':
                    await self.redis.aclose()
                await send(message)
            return await self.app(scope,receive,lifespan_send)
        if scope['type']!='http' or not (scope['path'] in ('/api/chat','/api/home','/api/events') or scope['path'].startswith('/api/documents')):
            return await self.app(scope,receive,send)
        if self.requests:
            key=(scope.get('client') or ('unknown',0))[0]
            now=time.monotonic()
            if self.redis is not None:
                from redis.exceptions import RedisError
                try:
                    hashed = hashlib.sha256(key.encode()).hexdigest()
                    count, wait = await self.redis.eval("""
                        local n = redis.call('INCR', KEYS[1])
                        if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
                        return {n, redis.call('TTL', KEYS[1])}
                    """, 1, 'omtc:rate:' + hashed, self.window)
                    allowed = count <= self.requests
                    wait = max(1, wait)
                except RedisError:
                    return await JSONResponse({'detail':'Rate limiter unavailable'}, status_code=503)(scope,receive,send)
            else:
                allowed, wait = self.local_limit(key, now)
            if not allowed:
                return await JSONResponse({'detail':'Request rate limit exceeded','code':'RATE_LIMITED'},
                    status_code=429,headers={'Retry-After':str(wait)})(scope,receive,send)
        if scope['path'] in ('/api/chat','/api/events'):
            return await self.read_body(scope,receive,send)
        return await self.app(scope,receive,send)

    def local_limit(self, key, now):
        with self.lock:
            for old,(start,_) in list(self.clients.items()):
                if now-start>=self.window: del self.clients[old]
            if key not in self.clients and len(self.clients)>=self.maximum:
                allowed=False; wait=self.window
            else:
                start,count=self.clients.get(key,(now,0))
                allowed=count<self.requests
                wait=max(1,math.ceil(self.window-(now-start)))
                self.clients[key]=(start,count+1 if allowed else count)
        return allowed, wait


    async def read_body(self, scope, receive, send):
        headers=dict(scope.get('headers',[]))
        try: declared=int(headers.get(b'content-length',b'0'))
        except ValueError: declared=0
        if declared>self.max_bytes:
            return await self.too_large(scope,receive,send)
        body=bytearray()
        while True:
            event=await receive()
            if event['type']=='http.disconnect': return
            body.extend(event.get('body',b''))
            if len(body)>self.max_bytes: return await self.too_large(scope,receive,send)
            if not event.get('more_body',False): break
        delivered=False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered=True
                return {'type':'http.request','body':bytes(body),'more_body':False}
            return await receive()
        await self.app(scope,replay,send)

    async def too_large(self,scope,receive,send):
        return await JSONResponse({'detail':'Request body exceeds the configured size limit','code':'BODY_TOO_LARGE'},status_code=413)(scope,receive,send)
