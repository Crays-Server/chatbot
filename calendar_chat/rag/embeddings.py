"""Configurable self-hosted embeddings; local hash vectors are test-only."""
import hashlib
import math
import os
import re
import json
import httpx


def tokens(text):
    return re.findall(r'[\w\u0B80-\u0BFF]+',text.casefold())[:5000]


class HashEmbeddings:
    model='development-hash-v1'
    dimensions=128

    def embed(self,texts):
        output=[]
        for text in texts:
            vector=[0.0]*self.dimensions
            for token in tokens(text):
                digest=hashlib.sha256(token.encode()).digest()
                vector[int.from_bytes(digest[:4],'big')%self.dimensions]+=1
            norm=math.sqrt(sum(value*value for value in vector)) or 1
            output.append([value/norm for value in vector])
        return output


class HTTPEmbeddings:
    def __init__(self,url,model='BAAI/bge-m3',dimensions=1024,client=None):
        self.model,self.dimensions=model,dimensions
        self.url=url.rstrip('/')+'/embeddings'
        headers={'Authorization':'Bearer '+os.environ['EMBEDDING_API_KEY']} if os.environ.get('EMBEDDING_API_KEY') else {}
        self.client=client or httpx.Client(timeout=15,trust_env=False,headers=headers)

    def embed(self,texts):
        if not texts or len(texts)>64 or any(len(text)>8000 for text in texts):
            raise ValueError('Embedding input exceeds limits')
        response=self.client.post(self.url,json={'model':self.model,'input':texts})
        response.raise_for_status()
        rows=response.json()['data']
        if sorted(row['index'] for row in rows)!=list(range(len(texts))):
            raise ValueError('Invalid embedding response indices')
        vectors=[row['embedding'] for row in sorted(rows,key=lambda row:row['index'])]
        if any(len(vector)!=self.dimensions or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in vector) for vector in vectors):
            raise ValueError('Invalid embedding dimensions or values')
        return vectors

    def close(self):
        self.client.close()


class CachedEmbeddings:
    def __init__(self,backend,client,ttl=300):
        self.backend,self.client,self.ttl=backend,client,ttl
        self.model,self.dimensions=backend.model,backend.dimensions

    def embed(self,texts):
        if len(texts)!=1:
            return self.backend.embed(texts)
        key='omtc:embedding:'+hashlib.sha256((self.model+str(self.dimensions)+texts[0]).encode()).hexdigest()
        try:
            raw=self.client.get(key)
            if raw:
                vector=json.loads(raw)
                if len(vector)==self.dimensions and all(isinstance(v,(int,float)) and math.isfinite(v) for v in vector):
                    return [vector]
        except Exception:
            pass  # Cache outage may bypass cache, never authorization.
        vectors=self.backend.embed(texts)
        try:
            self.client.setex(key,self.ttl,json.dumps(vectors[0]))
        except Exception:
            pass
        return vectors

    def close(self):
        self.client.close()
        if hasattr(self.backend,'close'):
            self.backend.close()
