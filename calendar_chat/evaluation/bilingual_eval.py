from ..rag.knowledge import LABELS


def language_metrics(result,expected_language,expected_quote=None):
    labels=LABELS[expected_language]
    return {'response_language_correct':result['response_language']==expected_language,
            'localized_label_correct':any(value in result['answer'] for value in labels.values()),
            'source_quote_preserved':expected_quote in result['answer'] if expected_quote else None,
            'translation_quality':'not_evaluated_original_quotes_only'}
