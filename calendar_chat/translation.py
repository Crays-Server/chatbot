"""Local exact-value translations. No network providers or generated translations."""
from __future__ import annotations

import json
from pathlib import Path

from .language import RESOURCES


class Terminology:
    def __init__(self, path: Path | None = None):
        self.data = json.loads((path or RESOURCES/'terminology.json').read_text(encoding='utf-8'))
        for key,item in self.data['labels'].items():
            if not all(item.get(lang) for lang in ('ta','en','tanglish')):
                raise ValueError(f'Incomplete label: {key}')
        self.descriptions = {}
        for item in self.data['description_translations']:
            if item.get('status') == 'verified' and item.get('source_reference'):
                key = item['category'],item['original'],item['language']
                if key in self.descriptions and self.descriptions[key]['text']!=item['text']:
                    raise ValueError(f'Conflicting verified translations for {key}')
                self.descriptions[key] = item

    def label(self, key: str, language: str, **slots) -> str:
        return self.data['labels'][key][language].format(**slots)

    def value(self, category: str, original: str | None, language: str) -> dict:
        if original is None:
            return {'original':None,'text':None,'translated':False,'translation_status':'MISSING'}
        description = self.descriptions.get((category,original,language))
        if description:
            return {'original':original,'text':description['text'],'translated':True,'translation_status':'VERIFIED_MAPPING','reference':description['source_reference']}
        if language != 'ta':
            # Existing predictions are Romanized Tamil, not verified English prose.
            return {'original':original,'text':original,'translated':False,
                'translation_status':'UNTRANSLATED' if category=='rasi_palan' and language=='en' else 'SOURCE_TEXT'}
        key = self.data.get('value_aliases',{}).get(category,{}).get(original,original)
        group = self.data['values'].get(category,{})
        text = group.get(language,{}).get(key)
        return {'original':original,'text':text or original,'translated':bool(text),
            'translation_status':'VERIFIED_MAPPING' if text else 'UNTRANSLATED',
            'reference':self.data['sources'].get(group.get('reference','')) if text else None}
