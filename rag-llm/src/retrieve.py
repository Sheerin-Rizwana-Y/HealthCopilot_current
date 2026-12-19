"""Compatibility import for authorized callers. Patient evidence needs a fresh report registry."""
from pipeline_lock import RAG_ROOT
from patient_index import IndexUnavailable, search


def retrieve(patient_id,query,top_k=3,*,authorized_reports=None):
    if authorized_reports is None:raise IndexUnavailable('authorized_report_registry_required')
    return search(RAG_ROOT,patient_id,query,top_k,authorized_reports)['items']


if __name__=='__main__':
    raise SystemExit('Use the authenticated report-retrieval API; standalone source-blind retrieval is disabled.')
