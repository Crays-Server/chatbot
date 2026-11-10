import os
import re
import math
import threading
import httpx


class MemoryVectors:
    """Development adapter; never presented as production vector search."""
    def __init__(self,dimensions):
        self.dimensions,self.points,self.lock=dimensions,{},threading.Lock()

    def upsert(self,points):
        with self.lock:
            self.points.update({point['id']:point for point in points})

    def verify(self,ids):
        with self.lock:
            return all(key in self.points for key in ids)

    def search(self,vector,tenant,document_ids,limit=20):
        with self.lock:
            matches=[(sum(a*b for a,b in zip(vector,point['vector'])),point) for point in self.points.values()
                     if point['payload']['tenant_id']==tenant and point['payload']['document_id'] in document_ids]
        return [{'id':point['id'],'score':score} for score,point in sorted(matches,key=lambda row:row[0],reverse=True)[:limit]]

    def delete(self,doc_id):
        with self.lock:
            self.points={key:point for key,point in self.points.items() if point['payload']['document_id']!=doc_id}


class QdrantVectors:
    def __init__(self,url,collection,dimensions,client=None):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',collection):
            raise ValueError('Invalid collection name')
        self.collection,self.dimensions=collection,dimensions
        headers={'api-key':os.environ['QDRANT_API_KEY']} if os.environ.get('QDRANT_API_KEY') else {}
        self.client=client or httpx.Client(base_url=url.rstrip('/'),timeout=15,trust_env=False,headers=headers)
        self.path='/collections/'+collection

    def ensure(self,create=False):
        response=self.client.get(self.path)
        if response.status_code==404 and create:
            response=self.client.put(self.path,json={'vectors':{'size':self.dimensions,'distance':'Cosine'}})
            response.raise_for_status()
            return
        response.raise_for_status()
        config=response.json()['result']['config']['params']['vectors']
        if config['size']!=self.dimensions or config['distance']!='Cosine':
            raise ValueError('Collection embedding configuration mismatch')

    def upsert(self,points):
        response=self.client.put(self.path+'/points',params={'wait':'true'},json={'points':points})
        response.raise_for_status()

    def verify(self,ids):
        response=self.client.post(self.path+'/points',json={'ids':ids,'with_payload':False,'with_vector':False})
        response.raise_for_status()
        return set(ids)=={str(row['id']) for row in response.json()['result']}

    def search(self,vector,tenant,document_ids,limit=20):
        if not document_ids:
            return []
        response=self.client.post(self.path+'/points/query',json={'query':vector,'limit':limit,'with_payload':False,
            'filter':{'must':[{'key':'tenant_id','match':{'value':tenant}},
                              {'key':'document_id','match':{'any':list(document_ids)}}]}})
        response.raise_for_status()
        return response.json()['result']['points']

    def delete(self,doc_id):
        response=self.client.post(self.path+'/points/delete',params={'wait':'true'},json={'filter':{'must':[{'key':'document_id','match':{'value':doc_id}}]}})
        response.raise_for_status()

    def close(self):
        self.client.close()
