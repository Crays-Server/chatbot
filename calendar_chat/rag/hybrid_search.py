import math
from collections import Counter
import sqlalchemy as sa

from calendar_db.knowledge_schema import chunks as C, documents as D
from .embeddings import tokens


class Indexer:
    def __init__(self,embeddings,vectors):
        self.embeddings,self.vectors=embeddings,vectors

    def index(self,document,chunks):
        for start in range(0,len(chunks),32):
            batch=chunks[start:start+32]
            embeddings=self.embeddings.embed([row['text'] for row in batch])
            if len(embeddings)!=len(batch):
                raise ValueError('Missing embeddings')
            points=[{'id':row['id'],'vector':vector,'payload':{'document_id':document['id'],'tenant_id':document['tenant_id']}}
                    for row,vector in zip(batch,embeddings)]
            self.vectors.upsert(points)
            if not self.vectors.verify([row['id'] for row in batch]):
                raise ValueError('Index verification failed')

    def delete(self,doc_id):
        self.vectors.delete(doc_id)


class HybridSearch:
    def __init__(self,documents,embeddings,vectors,reranker,threshold=.25):
        self.documents,self.embeddings,self.vectors,self.reranker=documents,embeddings,vectors,reranker
        self.threshold=threshold

    def search(self,query,user,limit=5):
        user.require()
        authorized={row['id']:row for row in self.documents.list(user) if row['status']=='READY'}
        if not authorized:
            return []
        with self.documents.engine.connect() as connection:
            rows=[dict(row) for row in connection.execute(sa.select(C).where(C.c.document_id.in_(authorized)).limit(10001)).mappings()]
        if len(rows)>10000:
            raise ValueError('Knowledge scope exceeds bounded retrieval capacity')
        terms=set(tokens(query))
        corpus=[Counter(tokens(row['text'])) for row in rows]
        average=sum(sum(counter.values()) for counter in corpus)/max(1,len(corpus))
        df={term:sum(term in counter for counter in corpus) for term in terms}
        lexical=[]
        for row,counter in zip(rows,corpus):
            length=sum(counter.values())
            score=sum(math.log(1+(len(rows)-df[t]+.5)/(df[t]+.5))*counter[t]*2.2/
                      (counter[t]+1.2*(.25+.75*length/max(1,average))) for t in terms if counter[t])
            if score>0:
                lexical.append((score,row['id']))
        lexical.sort(reverse=True)
        dense=self.vectors.search(self.embeddings.embed([query])[0],user.tenant,set(authorized),20)
        fused={}
        for ranked in ([key for _,key in lexical[:20]],[str(row['id']) for row in dense]):
            for rank,key in enumerate(ranked,1):
                fused[key]=fused.get(key,0)+1/(60+rank)
        canonical={row['id']:row for row in rows}
        candidates=[canonical[key] for key in sorted(fused,key=fused.get,reverse=True)[:20] if key in canonical]
        ranked=self.reranker.rank(query,candidates)
        output=[]
        for row in ranked:
            if row['confidence']<self.threshold:
                continue
            doc=authorized[row['document_id']]
            output.append({**row,'title':doc['title'],'source':doc['source'],'version':doc['version'],'tenant_id':doc['tenant_id']})
        return output[:limit]
