import os
from pathlib import Path
import tempfile
from uuid import UUID

MAX_BYTES=10*1024*1024


def checked_key(key):
    UUID(key)
    return key


class LocalStorage:
    def __init__(self, root):
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True)

    def put(self,key,content,kind):
        path=self.root/checked_key(key)
        fd,temp=tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(fd,'wb') as handle:
                handle.write(content)
            os.replace(temp,path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def get(self,key):
        with (self.root/checked_key(key)).open('rb') as handle:
            content=handle.read(MAX_BYTES+1)
        if len(content)>MAX_BYTES:
            raise ValueError('Stored object exceeds size limit')
        return content

    def delete(self,key):
        (self.root/checked_key(key)).unlink(missing_ok=True)


class S3Storage:
    def __init__(self,bucket,client=None):
        if client is None:
            import boto3
            from botocore.config import Config
            client=boto3.client('s3',config=Config(connect_timeout=3,read_timeout=15,retries={'max_attempts':2}))
        self.bucket,self.client=bucket,client

    def put(self,key,content,kind):
        self.client.put_object(Bucket=self.bucket,Key='documents/'+checked_key(key),Body=content,
                               ContentType=kind,ServerSideEncryption='AES256')

    def get(self,key):
        response=self.client.get_object(Bucket=self.bucket,Key='documents/'+checked_key(key))
        body=response['Body']
        try:
            if response['ContentLength']>MAX_BYTES:
                raise ValueError('Stored object exceeds size limit')
            content=body.read(MAX_BYTES+1)
            if len(content)>MAX_BYTES:
                raise ValueError('Stored object exceeds size limit')
            return content
        finally:
            body.close()

    def delete(self,key):
        self.client.delete_object(Bucket=self.bucket,Key='documents/'+checked_key(key))


def make_storage():
    backend=os.environ.get('DOCUMENT_STORAGE','local')
    if backend=='local':
        return LocalStorage(os.environ.get('DOCUMENT_ROOT','.local/documents'))
    if backend=='s3':
        return S3Storage(os.environ['DOCUMENT_BUCKET'])
    raise ValueError('Unknown DOCUMENT_STORAGE')
