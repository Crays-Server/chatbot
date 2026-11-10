def retrieval_metrics(retrieved, relevant, k=5):
    if k<1:
        raise ValueError('k must be positive')
    results=list(dict.fromkeys(retrieved))[:k]
    relevant=set(relevant)
    hits=len(set(results)&relevant)
    return {'precision_at_k':hits/k,
            'returned_precision':hits/len(results) if results else 0,
            'recall_at_k':hits/len(relevant) if relevant else None,
            'hits':hits,'retrieved':len(results),'relevant':len(relevant)}
