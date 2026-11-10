from datetime import datetime, timezone, timedelta
import hashlib
import json
import uuid

from fastapi import HTTPException
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from calendar_db.knowledge_schema import documents as D, chunks as C
from ..security import can_read, ROLES
from .storage import MAX_BYTES
from .article_extractor import extract_article
from .pdf_extractor import extract_pdf
from .chunking import chunk_pages


class DocumentService:
    def __init__(self,engine,storage,indexer=None):
        self.engine,self.storage,self.indexer=engine,storage,indexer

    def get(self,doc_id,user):
        user.require()
        with self.engine.connect() as connection:
            row=connection.execute(sa.select(D).where(D.c.id==doc_id,D.c.tenant_id==user.tenant,D.c.status!='DELETED')).mappings().first()
        if not row or not can_read(row,user):
            raise HTTPException(404,'Document not found')
        return dict(row)

    def list(self,user):
        user.require()
        with self.engine.connect() as connection:
            rows=connection.execute(sa.select(D).where(D.c.tenant_id==user.tenant,D.c.status!='DELETED').order_by(D.c.created_at.desc()).limit(501)).mappings().all()
        if len(rows)>500:
            raise HTTPException(413,'Document scope exceeds bounded retrieval capacity')
        return [dict(row) for row in rows if can_read(row,user)]

    def upload(self,content,kind,title,source,user,allowed_roles=(),allowed_users=(),replaces=None):
        user.require(['Admin','Content Manager','Editor'])
        if kind not in ('application/pdf','text/plain','text/html') or not content or len(content)>MAX_BYTES:
            raise HTTPException(400,'Unsupported file type or size')
        if kind=='application/pdf' and not content.startswith(b'%PDF-'):
            raise HTTPException(400,'Invalid PDF signature')
        if kind!='application/pdf':
            try:
                content.decode('utf-8',errors='strict')
            except UnicodeDecodeError:
                raise HTTPException(400,'Article must be UTF-8') from None
        if not 1<=len(title)<=300 or len(source)>1000 or len(allowed_users)>100 or not set(allowed_roles).issubset(ROLES):
            raise HTTPException(400,'Invalid document metadata')
        previous=self.get(replaces,user) if replaces else None
        if previous:
            self.require_write(previous,user)
        digest=hashlib.sha256(content).hexdigest()
        policy=[user.subject,sorted(allowed_roles),sorted(allowed_users),replaces]
        fingerprint=hashlib.sha256((digest+json.dumps(policy)).encode()).hexdigest()
        now=datetime.now(timezone.utc)
        doc_id=str(uuid.uuid4())
        row=dict(id=doc_id,tenant_id=user.tenant,owner_id=user.subject,title=title,source=source,kind=kind,
                 sha256=digest,fingerprint=fingerprint,logical_id=previous['logical_id'] if previous else doc_id,
                 version=previous['version']+1 if previous else 1,allowed_roles=list(allowed_roles),allowed_users=list(allowed_users),
                 storage_key=doc_id,status='PENDING',error_code=None,created_at=now,updated_at=now)
        self.storage.put(doc_id,content,kind)
        try:
            with self.engine.begin() as connection:
                connection.execute(D.insert().values(**row))
        except IntegrityError:
            self.storage.delete(doc_id)
            with self.engine.connect() as connection:
                duplicate=connection.execute(sa.select(D).where(D.c.tenant_id==user.tenant,D.c.fingerprint==fingerprint)).mappings().first()
            if duplicate and duplicate['status']!='DELETED' and can_read(duplicate,user):
                return dict(duplicate)
            raise HTTPException(409,'Document version conflict') from None
        except Exception:
            self.storage.delete(doc_id)
            raise
        return row

    def require_write(self,row,user):
        user.require(['Admin','Content Manager','Editor'])
        if row['tenant_id']!=user.tenant or (row['owner_id']!=user.subject and 'Admin' not in user.roles):
            raise HTTPException(403,'Document mutation denied')

    def process(self,doc_id):
        now=datetime.now(timezone.utc)
        # updated_at is the lease identity; stale jobs cannot publish after deletion/retry.
        with self.engine.begin() as connection:
            changed=connection.execute(D.update().where(D.c.id==doc_id,D.c.status=='PENDING').values(status='PROCESSING',updated_at=now))
            if not changed.rowcount:
                row=connection.execute(sa.select(D.c.status).where(D.c.id==doc_id)).scalar()
                return row in ('READY','EXTRACTED','DELETED')
            doc=dict(connection.execute(sa.select(D).where(D.c.id==doc_id)).mappings().one())
        try:
            content=self.storage.get(doc['storage_key'])
            if hashlib.sha256(content).hexdigest()!=doc['sha256']:
                raise ValueError('Object identity mismatch')
            pages=extract_pdf(content) if doc['kind']=='application/pdf' else extract_article(content,doc['kind'])
            rows=[dict(id=str(uuid.uuid5(uuid.UUID(doc_id),str(part['ordinal']))),document_id=doc_id,**part) for part in chunk_pages(pages)]
            if self.indexer:
                self.indexer.index(doc,rows)
            with self.engine.begin() as connection:
                current=connection.execute(sa.select(D.c.status,D.c.updated_at).where(D.c.id==doc_id).with_for_update()).one()
                stamp=current.updated_at.replace(tzinfo=timezone.utc) if current.updated_at.tzinfo is None else current.updated_at
                if current.status!='PROCESSING' or stamp!=now:
                    return False
                connection.execute(C.delete().where(C.c.document_id==doc_id))
                connection.execute(C.insert(),rows)
                connection.execute(D.update().where(D.c.id==doc_id).values(status='READY' if self.indexer else 'EXTRACTED',error_code=None,updated_at=datetime.now(timezone.utc)))
            return True
        except Exception:
            with self.engine.begin() as connection:
                connection.execute(D.update().where(D.c.id==doc_id,D.c.status=='PROCESSING',D.c.updated_at==now).values(status='FAILED',error_code='INGESTION_FAILED',updated_at=datetime.now(timezone.utc)))
            return False

    def reindex(self,doc_id,user):
        row=self.get(doc_id,user)
        self.require_write(row,user)
        with self.engine.begin() as connection:
            changed=connection.execute(D.update().where(D.c.id==doc_id,D.c.status!='PROCESSING').values(status='PENDING',error_code=None,updated_at=datetime.now(timezone.utc)))
        if not changed.rowcount:
            raise HTTPException(409,'Document processing; inspect stale worker before retry')
        return self.get(doc_id,user)

    def delete(self,doc_id,user):
        row=self.get(doc_id,user)
        self.require_write(row,user)
        with self.engine.begin() as connection:
            connection.execute(D.update().where(D.c.id==doc_id).values(status='DELETED',fingerprint=hashlib.sha256(('deleted:'+doc_id).encode()).hexdigest(),updated_at=datetime.now(timezone.utc)))
            connection.execute(C.delete().where(C.c.document_id==doc_id))
        if self.indexer:
            self.indexer.delete(doc_id)
        self.storage.delete(row['storage_key'])
