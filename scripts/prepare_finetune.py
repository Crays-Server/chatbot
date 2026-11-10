"""Prepare a reviewable JSONL fine-tuning set from the frozen QA corpus.

This only prepares data. It never calls a model provider or claims that training ran.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, default=Path('tests/chatbot/cases/corpus-v2.json'))
    parser.add_argument('--output', type=Path, default=Path('artifacts/finetune/calendar_chat.jsonl'))
    args = parser.parse_args()
    source = json.loads(args.input.read_text(encoding='utf-8'))
    cases = source['cases']
    rows = []
    for case in cases:
        messages = []
        for step in case.get('steps', []):
            messages.append({'role': 'user', 'content': step['message']})
        if not messages:
            continue
        expected = case.get('expected', {})
        target = {
            'status': expected.get('status'),
            'intent': expected.get('intent'),
            'response_language': expected.get('response_language'),
            'detected_language': expected.get('detected_language'),
            'data': expected.get('data', expected.get('day', expected.get('records'))),
        }
        rows.append({'case_id': case['id'], 'messages': messages + [
            {'role': 'assistant', 'content': json.dumps(target, ensure_ascii=False, sort_keys=True)}
        ]})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', encoding='utf-8', newline='\n') as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    manifest = args.output.with_suffix('.manifest.json')
    manifest.write_text(json.dumps({'source': str(args.input), 'rows': len(rows), 'sha256': digest,
                                    'status': 'prepared_only', 'provider_training': False},
                                   indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'output': str(args.output), 'rows': len(rows), 'sha256': digest,
                      'status': 'prepared_only'}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
