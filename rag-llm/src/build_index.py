"""Generation builder compatibility entry; durable report jobs supply trusted provenance."""
from pipeline_lock import RAG_ROOT
from patient_index import add_report, IndexUnavailable, embedding_model, MODEL_NAME


def build_index(patient_id,*,report_record=None,extract=None,registry=None):
    if report_record is None or extract is None or registry is None:
        raise IndexUnavailable('trusted_job_required')
    return add_report(RAG_ROOT,patient_id,report_record,extract,registry)


if __name__=='__main__':
    raise SystemExit('Use python -m app.report_worker; legacy directory rebuild requires an approved import.')
