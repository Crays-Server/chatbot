from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from ..security import identity, Identity
from .storage import MAX_BYTES

router=APIRouter(prefix='/api/documents',tags=['documents'])


def service(request):
    result=getattr(request.app.state,'documents',None)
    if result is None:
        raise HTTPException(503,'Document service disabled')
    return result


def schedule(request,tasks,doc_id):
    jobs=request.app.state.jobs
    if jobs:
        jobs.submit(doc_id)
    else:
        tasks.add_task(service(request).process,doc_id)


@router.post('',status_code=202)
async def upload(request:Request,tasks:BackgroundTasks,title:str=Query(min_length=1,max_length=300),source:str=Query(default='',max_length=1000),
                 allowed_roles:list[str]=Query(default=[]),allowed_users:list[str]=Query(default=[]),replaces:str|None=None,user:Identity=Depends(identity)):
    user.require(['Admin','Content Manager','Editor'])
    active=service(request)
    content=bytearray()
    async for part in request.stream():
        content.extend(part)
        if len(content)>MAX_BYTES:
            raise HTTPException(413,'Document exceeds size limit')
    kind=request.headers.get('content-type','').split(';')[0].lower()
    row=await run_in_threadpool(active.upload,bytes(content),kind,title,source,user,allowed_roles,allowed_users,replaces)
    if row['status']=='PENDING':
        try:
            await run_in_threadpool(schedule,request,tasks,row['id'])
        except Exception:
            raise HTTPException(503,'Queue unavailable; pending document retained for retry') from None
    return row


@router.get('')
def list_documents(request:Request,user:Identity=Depends(identity)):
    return service(request).list(user)


@router.get('/{doc_id}')
def get_document(doc_id:str,request:Request,user:Identity=Depends(identity)):
    return service(request).get(doc_id,user)


@router.get('/{doc_id}/content')
def download(doc_id:str,request:Request,user:Identity=Depends(identity)):
    active=service(request)
    row=active.get(doc_id,user)
    return Response(active.storage.get(row['storage_key']),media_type='application/octet-stream',
                    headers={'Content-Disposition':'attachment; filename="document"','Cache-Control':'no-store'})


@router.post('/{doc_id}/reindex',status_code=202)
def reindex(doc_id:str,request:Request,tasks:BackgroundTasks,user:Identity=Depends(identity)):
    row=service(request).reindex(doc_id,user)
    schedule(request,tasks,doc_id)
    return row


@router.delete('/{doc_id}',status_code=204)
def delete(doc_id:str,request:Request,user:Identity=Depends(identity)):
    service(request).delete(doc_id,user)
