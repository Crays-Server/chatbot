import math
import os
import httpx
from .embeddings import tokens


class LexicalReranker:
    model='development-lexical-v1'

    def rank(self,query,rows):
        terms=set(tokens(query))
        return sorted([{**row,'confidence':len(terms.intersection(tokens(row['text'])))/max(1,len(terms))} for row in rows],
                      key=lambda row:row['confidence'],reverse=True)


class HTTPReranker:
    def __init__(self,url,model='BAAI/bge-reranker-v2-m3',client=None):
        self.url,self.model=url,model
        headers={'Authorization':'Bearer '+os.environ['RERANK_API_KEY']} if os.environ.get('RERANK_API_KEY') else {}
        self.client=client or httpx.Client(timeout=15,trust_env=False,headers=headers)

    def rank(self,query,rows):
        if not rows:
            return []
        response=self.client.post(self.url,json={'model':self.model,'query':query,'documents':[row['text'] for row in rows],'top_n':len(rows)})
        response.raise_for_status()
        results=response.json()['results']
        seen=set()
        output=[]
        for item in results:
            index=item['index']
            score=float(item['relevance_score'])
            if index in seen or not isinstance(index,int) or not 0<=index<len(rows) or not math.isfinite(score) or not 0<=score<=1:
                raise ValueError('Invalid normalized reranker response')
            seen.add(index)
            output.append({**rows[index],'confidence':score})
        return sorted(output,key=lambda row:row['confidence'],reverse=True)

    def close(self):
        self.client.close()
