"""Strict extractive grounding: generated prose is never trusted as evidence."""
import json
import re
from pydantic import BaseModel, ConfigDict, Field


class Claim(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: str = Field(max_length=100)
    quote: str = Field(min_length=12, max_length=2000)


class Answer(BaseModel):
    model_config = ConfigDict(extra='forbid')
    claims: list[Claim] = Field(max_length=5)


def validate_answer(raw, evidence):
    if len(raw) > 12000:
        raise ValueError('Generated answer too large')
    result = Answer.model_validate_json(raw)
    sources = {row['id']:row for row in evidence}
    accepted = []
    for claim in result.claims:
        source = sources.get(claim.source_id)
        if source is None or claim.quote not in source['text']:
            raise ValueError('Unsupported claim or citation')
        if re.search(r'\b(?:19|20|21)\d{2}\b|\d{1,2}:\d{2}|\d+[/-]\d+', claim.quote):
            raise ValueError('Calendar-like dates and clocks require structured data')
        if re.search(r'falls on|occurs on|ends at|today.{0,40}(?:tithi|thithi|nakshatra|festival)|இன்று.{0,30}திதி',claim.quote,re.I):
            raise ValueError('Calendar occurrence assertions require structured data')
        accepted.append({'quote':claim.quote, 'source':source})
    return accepted
