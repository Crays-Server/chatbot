"""Finite reference grammar and deterministic localized date responses."""
import re

from .language import ALIASES, contains, normalize


PHRASES = {
    'weekday': ('which weekday is that', 'what weekday is that', 'what day is it',
                'which day is that', 'what day is that', 'which weekday is',
                'அது என்ன கிழமை', 'அது எந்த கிழமை', 'அன்று என்ன கிழமை',
                'adhu enna kizhamai', 'athu enna kizhamai', 'andru enna kizhamai'),
    'remaining': ('how many days are left', 'how many days left', 'how many days until that',
                  'இன்னும் எத்தனை நாட்கள் உள்ளன', 'இன்னும் எத்தனை நாட்கள்',
                  'innum ethana naal irukku', 'innum ethanai naatkal'),
    'details': ('what about that date', 'tell me more about it', 'tell me more about that',
                'அந்த தேதியை பற்றி சொல்லுங்கள்', 'அதை பற்றி மேலும் சொல்லுங்கள்',
                'andha thethi pathi sollu', 'adha pathi innum sollu'),
}


def followup_action(text):
    # Accept a finite question plus optional explicit date; never match a phrase
    # embedded in a new independent request or arbitrary document question.
    cleaned = re.sub(r'(?<!\d)\d{1,4}[/-]\d{1,2}[/-]\d{1,4}(?!\d)', ' ', normalize(text))
    for phrases in ALIASES['dates'].values():
        for phrase in phrases:
            if contains(cleaned, phrase):
                cleaned = re.sub(r'(?<![\w\u0B80-\u0BFF])'+re.escape(normalize(phrase))+r'(?![\w\u0B80-\u0BFF])', ' ', cleaned)
    cleaned = ' '.join(cleaned.split())
    for action, phrases in PHRASES.items():
        if cleaned in phrases:
            return action
    return None


WEEKDAYS = {
    'en': ('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'),
    'ta': ('திங்கள்','செவ்வாய்','புதன்','வியாழன்','வெள்ளி','சனி','ஞாயிறு'),
    'tanglish': ('Thingal','Sevvai','Budhan','Viyazhan','Velli','Sani','Nyayiru'),
}


def weekday_answer(target, language):
    return f'{WEEKDAYS[language][target.weekday()]}, {target.isoformat()}.'


def remaining_answer(target, today, language):
    days = (target-today).days
    templates = {'en':'Days remaining until {date}: {days}.',
                 'ta':'{date} வரை மீதமுள்ள நாட்கள்: {days}.',
                 'tanglish':'{date} varai meedhamulla naatkal: {days}.'}
    return templates[language].format(date=target.isoformat(),days=days)
