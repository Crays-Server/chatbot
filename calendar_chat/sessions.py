"""Versioned JSON and Redis sessions with ownership-checked atomic commits."""
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
import os
import re
import secrets
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field
from datetime import date
from .conversation import ConversationState, PendingQuery, LastAnswer, SessionStore
from .language import DateResult


class SessionBackend(Protocol):
    def session(self, token: str | None): ...


class Dates(BaseModel):
    model_config = ConfigDict(extra='forbid')
    start: date | None = None
    end: date | None = None
    mode: str = Field(default='day', max_length=20)
    error: str | None = None


class Query(BaseModel):
    model_config = ConfigDict(extra='forbid')
    intent: str = Field(max_length=64)
    rasi: str | None = None
    dates: Dates
    festival: tuple[str, bool, str] | None = None
    missing: list[str] = Field(max_length=8)
    input_language: str
    timing_filters: dict[str, str]


class Answer(BaseModel):
    model_config = ConfigDict(extra='forbid')
    date: date
    answer_type: str = Field(max_length=64)
    festival: tuple[str, bool, str] | None = None
    source_ids: list[int] = Field(default_factory=list,max_length=50)


class Payload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = 1
    preferred_language: str | None = None
    detected_language: str | None = None
    pending: Query | None = None
    last_query: Query | None = None
    knowledge_query: str | None = Field(default=None,max_length=1000)
    last_answer: Answer | None = None


def encode(state):
    return Payload.model_validate({'version': 1, **asdict(state)}).model_dump_json()


def decode(raw):
    if len(raw) > 16384:
        raise ValueError('Session payload too large')
    value = Payload.model_validate_json(raw)
    if value.version != 1:
        raise ValueError('Unsupported session version')
    def query(item):
        if item is None:
            return None
        data = item.model_dump()
        data['dates'] = DateResult(**data['dates'])
        return PendingQuery(**data)
    return ConversationState(query(value.pending), value.preferred_language,
                             value.detected_language, query(value.last_query), value.knowledge_query,
                             LastAnswer(**value.last_answer.model_dump()) if value.last_answer else None)


class RedisSessionStore:
    def __init__(self, client, ttl_seconds=1800, namespace='omtc:sessions', lease_seconds=120):
        self.client, self.ttl, self.namespace, self.lease = client, ttl_seconds, namespace, lease_seconds

    @contextmanager
    def session(self, token, owner='anonymous'):
        if not token or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            token = secrets.token_urlsafe(32)
        key = self.namespace + ':' + hashlib.sha256((owner + ':' + token).encode()).hexdigest()
        if not self.client.exists(key):
            token = secrets.token_urlsafe(32)
            key = self.namespace + ':' + hashlib.sha256((owner + ':' + token).encode()).hexdigest()
        lock = self.client.lock(key + ':lock', timeout=self.lease, blocking_timeout=3)
        if not lock.acquire():
            raise RuntimeError('Session busy')
        try:
            raw = self.client.get(key)
            state = decode(raw) if raw else ConversationState()
            yield token, state
            # A slow/stale worker must never overwrite a newer lock holder.
            saved = self.client.eval("""
                if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
                redis.call('set', KEYS[2], ARGV[2], 'EX', ARGV[3])
                return 1
            """, 2, key + ':lock', key, lock.local.token, encode(state), self.ttl)
            if not saved:
                raise RuntimeError('Session lease expired')
        finally:
            if lock.owned():
                lock.release()

    def close(self):
        self.client.close()


def make_sessions():
    backend = os.environ.get('SESSION_BACKEND', 'memory')
    if backend == 'memory':
        return SessionStore()
    if backend != 'redis':
        raise ValueError('SESSION_BACKEND must be memory or redis')
    import redis
    url = os.environ['REDIS_URL']
    client = redis.Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3)
    client.ping()
    return RedisSessionStore(client)
