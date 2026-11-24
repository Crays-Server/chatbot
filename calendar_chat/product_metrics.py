"""Opt-in content-free event aggregates, bounded and process-local, not a user tracker."""
from collections import Counter
from datetime import datetime, timezone
import threading
from typing import Literal

from pydantic import BaseModel, ConfigDict


class ProductEvent(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    event: Literal['home_opened','chat_opened','suggestion_tapped','followup_tapped']
    category: Literal['calendar_by_date','nalla_neram','thithi','nakshatra','festival',
        'important_days','rasi_palan','yogam','panchangam','chandrashtamam','muhurtham','vasthu','kari'] | None = None


class ProductMetrics:
    def __init__(self):
        self.lock=threading.Lock()
        self.days={}

    def record(self,tenant,event):
        day=datetime.now(timezone.utc).date().isoformat()
        with self.lock:
            self.days={key:value for key,value in self.days.items() if key[1]>=day}
            if len(self.days)>=1000 and (tenant,day) not in self.days:return
            counts=self.days.setdefault((tenant,day),Counter())
            counts[(event.event,event.category)]+=1

    def snapshot(self,tenant):
        with self.lock:
            return [{'day':day,'event':event,'category':category,'count':count}
                for (owner,day),counts in self.days.items() if owner==tenant
                for (event,category),count in counts.items()]
