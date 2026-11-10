"""Bounded, expiring, session-scoped pending queries. No calendar database writes."""
from __future__ import annotations

import secrets
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date

from .language import DateResult


@dataclass
class PendingQuery:
    intent: str
    rasi: str | None = None
    dates: DateResult = field(default_factory=DateResult)
    festival: tuple | None = None
    missing: list[str] = field(default_factory=list)
    input_language: str = 'en'
    timing_filters: dict = field(default_factory=dict)


@dataclass
class LastAnswer:
    date: date
    answer_type: str
    festival: tuple[str, bool, str] | None = None
    source_ids: list[int] = field(default_factory=list)


@dataclass
class ConversationState:
    pending: PendingQuery | None = None
    preferred_language: str | None = None
    detected_language: str | None = None
    last_query: PendingQuery | None = None
    knowledge_query: str | None = None
    last_answer: LastAnswer | None = None

    def summary(self):
        return {'preferred_language':self.preferred_language,'detected_language':self.detected_language,
            'last_intent':self.last_query.intent if self.last_query else None,
            'pending':None if self.pending is None else {
                'intent':self.pending.intent,'rasi':self.pending.rasi,
                'date':str(self.pending.dates.start) if self.pending.dates.start else None,
                'end_date':str(self.pending.dates.end) if self.pending.dates.end else None,
                'missing':self.pending.missing,'input_language':self.pending.input_language}}


@dataclass
class Entry:
    state: ConversationState = field(default_factory=ConversationState)
    last_seen: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)
    users: int = 0
    owner: str = 'anonymous'


class SessionCapacityError(RuntimeError):
    pass


class SessionStore:
    """One store per app instance; independent states and locks per opaque cookie."""
    def __init__(self, ttl_seconds=1800, max_sessions=1000, clock=time.monotonic):
        self.ttl = ttl_seconds
        self.maximum = max_sessions
        self.clock = clock
        self.entries = {}
        self.lock = threading.Lock()

    @contextmanager
    def session(self, token: str | None, owner='anonymous'):
        with self.lock:
            now = self.clock()
            for key,entry in list(self.entries.items()):
                if not entry.users and now-entry.last_seen>=self.ttl:
                    del self.entries[key]
            if token not in self.entries or self.entries[token].owner != owner:
                if len(self.entries)>=self.maximum:
                    raise SessionCapacityError('Conversation capacity reached')
                token = secrets.token_urlsafe(32)
                self.entries[token] = Entry(last_seen=now, owner=owner)
            entry = self.entries[token]
            entry.users += 1
        try:
            with entry.lock:
                yield token,entry.state
        finally:
            with self.lock:
                entry.users -= 1
                entry.last_seen = self.clock()
