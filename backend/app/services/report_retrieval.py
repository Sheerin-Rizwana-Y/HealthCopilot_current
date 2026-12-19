"""Authorized PR02 report registry boundary for generation indexing and retrieval."""
from collections import Counter
from fastapi import HTTPException
from ..config import settings
from .rag_service import _load_rag_module

MAX_REPORTS=1000


def registry(collection,patient):
    core=_load_rag_module('patient_index')
    rows=list(collection.find({'patient_id':patient}).limit(MAX_REPORTS+1))
    if len(rows)>MAX_REPORTS:raise core.IndexUnavailable('report_capacity')
    refs={}
    for row in rows:
        if row.get('deleted_at') or row.get('is_deleted') or row.get('access_revoked'):continue
        try:ref=core.report_ref(row)
        except core.IndexUnavailable:continue # Legacy identities require an approved import.
        if ref['report_id'] in refs:raise core.IndexUnavailable('duplicate_report_identity')
        refs[ref['report_id']]=ref
    return refs,rows


def evaluate(collection,patient,query=None,top_k=3):
    core=_load_rag_module('patient_index')
    result={'state':'index_unavailable','generation_id':None,'recovered':False,'items':[],
        'embedding_model':core.MODEL_NAME,'report_states':{},'membership_complete':False,'missing_indexed_report_ids':None,'reason':None}
    try:
        refs,rows=registry(collection,patient)
        result['report_states']=dict(Counter(r.get('index_status','legacy') for r in rows))
        loaded=core.load(settings.rag_root,patient,refs)
        indexed={r['report_id'] for r in rows if r.get('index_status')=='indexed' and not r.get('deleted_at') and not r.get('is_deleted') and not r.get('access_revoked')}
        members=set(loaded['metadata']['reports']) if loaded else set()
        result['membership_complete']=indexed<=members
        result['missing_indexed_report_ids']=sorted(indexed-members)
        if loaded is None:
            result.update(state='index_unavailable' if indexed else 'no_indexed_documents',reason='published_membership_missing' if indexed else None)
            return result
        result.update(generation_id=loaded['descriptor']['id'],recovered=loaded['recovered'],state='success' if members else 'no_indexed_documents')
        if query is not None:
            result.update(core.search(settings.rag_root,patient,query,top_k,refs,loaded=loaded))
        # Sources are checked again after filesystem/model work. No stale report membership escape.
        fresh,_=registry(collection,patient)
        if not core.authorized(loaded['metadata'],fresh):raise core.IndexUnavailable('source_access_changed')
        texts={rid:' '.join(c['text'] for c in loaded['metadata']['chunks'] if c['report_id']==rid) for rid in members}
        result['synthetic_verified']=bool(patient=='demo_patient' and texts and all(
            'SYNTHETIC MEDICAL REPORT - TEST ONLY' in t and 'Patient: Demo Patient' in t for t in texts.values()))
        return result
    except core.IndexUnavailable as exc:
        result.update(state='index_unavailable',reason=exc.code,items=[],synthetic_verified=False,membership_complete=False,missing_indexed_report_ids=None)
    except Exception:
        result.update(state='retrieval_failure',reason='retrieval_failed',items=[],synthetic_verified=False,membership_complete=False,missing_indexed_report_ids=None)
    return result
