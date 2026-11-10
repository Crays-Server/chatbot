"""Untrusted semantic proposals; authoritative values are resolved separately."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


Intent = Literal['calendar_by_date','festival','important_days','festival_information',
                 'panchangam','thithi','nakshatra','yogam','rasi_palan','nalla_neram',
                 'muhurtham','vasthu','kari','chandrashtamam','rahu_kalam','yamagandam',
                 'kuligai','karana','paksha','weekday','days_remaining','knowledge',
                 'astronomical_event_search','greeting','help','unsupported']


class Entities(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    festival: str | None = Field(default=None,max_length=200)
    rasi: str | None = Field(default=None,max_length=80)
    nakshatra: str | None = Field(default=None,max_length=100)
    tithi: str | None = Field(default=None,max_length=80)
    personal: bool = False


class DateReference(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    kind: Literal['none','today','tomorrow','yesterday','festival','previous_answer','next_year'] = 'none'
    year: int | None = Field(default=None,ge=1900,le=2199)
    upcoming: bool = False


class Understanding(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    intent: Intent
    secondary_intents: list[Intent] = Field(default_factory=list,max_length=4)
    entities: Entities = Field(default_factory=Entities)
    date_reference: DateReference = Field(default_factory=DateReference)
    # A model candidate is never an execution input.
    resolved_date: date | None = None
    language: Literal['ta','tanglish','en','mixed'] = 'en'
    is_follow_up: bool = False
    missing_parameters: list[Literal['date','rasi','festival','nakshatra']] = Field(default_factory=list,max_length=4)
    needs_clarification: bool = False
    confidence: float = Field(ge=0,le=1,allow_inf_nan=False)

    @field_validator('intent',mode='before')
    @classmethod
    def compatible_names(cls,value):
        return {'festival_search':'festival','tithi_search':'thithi',
                'nakshatra_search':'nakshatra','knowledge_search':'knowledge'}.get(value,value) if isinstance(value,str) else value
