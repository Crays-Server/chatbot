from ..ai.answer_validator import validate_answer


def answer_metrics(raw,evidence):
    try:
        claims=validate_answer(raw,evidence)
    except ValueError:
        return {'grounded':False,'citation_correct':False,'unsupported_answer':True,'claim_count':0}
    return {'grounded':bool(claims),'citation_correct':all(row['source']['id'] for row in claims),
            'unsupported_answer':False,'claim_count':len(claims)}
