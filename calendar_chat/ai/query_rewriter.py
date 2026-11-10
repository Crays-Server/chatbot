import unicodedata


def rewrite(query: str) -> str:
    """Conservative rewrite: never substitute dates, names or calendar entities.

    Tanglish spelling variation remains the reviewed alias dictionary's job.
    """
    return ' '.join(unicodedata.normalize('NFC', query).split())
