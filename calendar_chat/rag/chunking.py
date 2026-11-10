import re
import unicodedata

INJECTION = re.compile(r'ignore\s+(?:all|previous|prior)|system\s+prompt|<\|(?:system|assistant)|developer\s+message',re.I)


def chunk_pages(pages, size=1200, overlap=150):
    if not 0 <= overlap < size:
        raise ValueError('Invalid chunk overlap')
    output=[]
    for page in pages:
        text=' '.join(unicodedata.normalize('NFC',page['text']).split())
        for start in range(0,len(text),size-overlap):
            part=text[start:start+size]
            if len(part.strip()) < 12 or INJECTION.search(part):
                continue
            output.append({'text':part,'page':page['page'],'section':page['section'],'ordinal':len(output)})
            if len(output)>2000:
                raise ValueError('Too many chunks')
    if not output:
        raise ValueError('No usable evidence')
    return output
