"""PR03 patient-scoped retrieval and diagnostics; never invokes an external model."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, field_validator
from .schemas import StrictModel
from .dependencies import get_current_user, require_permission, require_patient_access
from .database import db
from .services import report_retrieval

router=APIRouter(tags=['Report retrieval'])

class RetrievalQuery(StrictModel):
    query:str=Field(min_length=1,max_length=2000)
    top_k:int=Field(default=3,ge=1,le=10,strict=True)
    @field_validator('query')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():raise ValueError('Query cannot be blank')
        return value


def recheck(patient,user):
    current=db.users.find_one({'username':user['username'],'is_active':True})
    if not current or current.get('approval_status','active')!='active' or current.get('token_version',0)!=user.get('token_version',0):
        raise HTTPException(401,'Session unavailable')
    require_permission(current,'reports.read');require_patient_access(patient,current)
    return current


def recheck_sources(patient,user,items):
    recheck(patient,user)
    refs,_=report_retrieval.registry(db.reports,patient)
    for item in items:
        ref=refs.get(item['report_id'])
        if not ref or ref['sha256']!=item['document_id'] or ref['original_filename']!=item['source_file']:
            raise HTTPException(503,'Report evidence access changed')


def retrieve_authorized(patient,user,query=None,top_k=3):
    recheck(patient,user)
    result=report_retrieval.evaluate(db.reports,patient,query,top_k)
    recheck(patient,user)
    return result


@router.post('/api/v1/patients/{patient_id}/report-retrieval')
def retrieve_report_evidence(patient_id:str,payload:RetrievalQuery,user=Depends(get_current_user)):
    result=retrieve_authorized(patient_id,user,payload.query,payload.top_k)
    result.pop('synthetic_verified',None)
    return result


@router.get('/api/v1/patients/{patient_id}/report-index')
def report_index_status(patient_id:str,user=Depends(get_current_user)):
    result=retrieve_authorized(patient_id,user)
    result.pop('synthetic_verified',None)
    return result
