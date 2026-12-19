"""Real FAISS on temporary storage; deterministic offline vectors, no network/model download."""
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import numpy as np
import pytest

SRC=Path(__file__).resolve().parents[2]/'rag-llm'/'src'
sys.path.insert(0,str(SRC))
import patient_index as core

class OfflineModel:
    def encode(self,texts,**kwargs):
        result=np.zeros((len(texts),384),dtype='float32')
        for n,text in enumerate(texts):
            for word in text.split():result[n,int(core.digest(word.encode())[:8],16)%384]+=1
        result/=np.linalg.norm(result,axis=1,keepdims=True)
        return result

@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(core,'embedding_model',lambda:OfflineModel())


def report(patient='SYN-A',rid='report1',text='Synthetic observation alpha'):
    sha=core.digest(text.encode())
    row={'patient_id':patient,'report_id':rid,'sha256':sha,'original_filename':'synthetic.pdf','page_count':1}
    extracted={'patient_id':patient,'document_id':sha,'pages':[{'page':1,'text':text}]}
    return row,extracted


def add(root,rid='report1',text='Synthetic observation alpha',patient='SYN-A',refs=None):
    row,extracted=report(patient,rid,text)
    registry=refs if refs is not None else {}
    registry[rid]=core.report_ref(row)
    result=core.add_report(root,patient,row,lambda:extracted,lambda:registry)
    return result,registry


def rewrite_manifest(root,patient,descriptor,mutate):
    base=core.folder(root,patient)/'generations'/descriptor['id']
    metadata=json.loads((base/'metadata.json').read_text());manifest=json.loads((base/'manifest.json').read_text())
    mutate(metadata,manifest)
    (base/'metadata.json').write_bytes(core.encoded(metadata))
    manifest['metadata_sha256']=core.digest((base/'metadata.json').read_bytes())
    (base/'manifest.json').write_bytes(core.encoded(manifest))
    descriptor['sha256']=core.digest((base/'manifest.json').read_bytes())


def test_creation_reload_query_and_idempotent_status_reconciliation(tmp_path,model,monkeypatch):
    result,refs=add(tmp_path)
    loaded=core.load(tmp_path,'SYN-A',refs)
    assert loaded['index'].d==384 and loaded['index'].ntotal==1
    original=core.pointer(tmp_path,'SYN-A')
    def forbidden(*args):pytest.fail('Already published report must not embed/extract again')
    monkeypatch.setattr(core,'vectors_for',forbidden)
    row,_=report()
    again=core.add_report(tmp_path,'SYN-A',row,forbidden,lambda:refs)
    assert again['reconciled'] and again['generation_id']==result['generation_id']
    assert core.pointer(tmp_path,'SYN-A')==original
    code='import patient_index as c,json,sys; r=c.load(sys.argv[1],"SYN-A",json.loads(sys.argv[2])); assert r["index"].ntotal==1; print("reload-ok")'
    env={**os.environ,'PYTHONPATH':str(SRC)}
    process=subprocess.run([sys.executable,'-B','-c',code,str(tmp_path),json.dumps(refs)],env=env,capture_output=True,text=True,timeout=30)
    assert process.returncode==0,process.stderr
    assert process.stdout.strip()=='reload-ok'


def test_empty_missing_and_legacy_fail_closed(tmp_path,model):
    assert core.search(tmp_path,'SYN-A','synthetic',3,{})['state']=='no_indexed_documents'
    base=core.folder(tmp_path,'SYN-A');base.mkdir(parents=True)
    descriptor=core.publish(tmp_path,'SYN-A',[],{})
    assert core.search(tmp_path,'SYN-A','synthetic',3,{})['state']=='no_indexed_documents'
    (base/'CURRENT.json').unlink()
    with pytest.raises(core.IndexUnavailable,match='pointer_missing'):core.load(tmp_path,'SYN-A')
    legacy=core.folder(tmp_path,'SYN-B');legacy.mkdir()
    (legacy/'index.pkl').write_bytes(b'not-deserialized')
    with pytest.raises(core.IndexUnavailable,match='legacy_import_required'):core.load(tmp_path,'SYN-B')

@pytest.mark.parametrize('artifact',['index.faiss','metadata.json','manifest.json'])
@pytest.mark.parametrize('damage',['missing','corrupt'])
def test_invalid_current_recovers_only_verified_previous(tmp_path,model,artifact,damage):
    first,refs=add(tmp_path)
    second,refs=add(tmp_path,'report2','Synthetic second beta',refs=refs)
    base=core.folder(tmp_path,'SYN-A')/'generations'/second['generation_id']
    if damage=='missing':(base/artifact).unlink()
    else:(base/artifact).write_bytes(b'corrupted')
    loaded=core.load(tmp_path,'SYN-A',refs)
    assert loaded['recovered'] and loaded['descriptor']['id']==first['generation_id']
    refs.pop('report1')
    with pytest.raises(core.IndexUnavailable):core.load(tmp_path,'SYN-A',refs)
    assert (base.parent/first['generation_id']/'index.faiss').exists()

@pytest.mark.parametrize('case',['patient','model','dimension','duplicate','report','page','ordinal','text','count'])
def test_validation_invariants_even_with_matching_checksums(tmp_path,model,case):
    result,refs=add(tmp_path);descriptor=core.pointer(tmp_path,'SYN-A')['current']
    def mutate(meta,manifest):
        if case=='patient':meta['patient_id']='SYN-B'
        if case=='model':manifest['embedding']['model_name']='unapproved-model'
        if case=='dimension':manifest['embedding']['dimension']=12
        if case=='duplicate':meta['chunks'].append(deepcopy(meta['chunks'][0]))
        if case=='report':meta['chunks'][0]['report_id']='foreign'
        if case=='page':meta['chunks'][0]['page']=2
        if case=='ordinal':meta['chunks'][0]['ordinal']=3
        if case=='text':meta['chunks'][0]['text']='changed content'
        if case=='count':manifest['vector_count']=2
    rewrite_manifest(tmp_path,'SYN-A',descriptor,mutate)
    with pytest.raises(core.IndexUnavailable):core.validate_generation(tmp_path,'SYN-A',descriptor)

@pytest.mark.parametrize('stage',['extract','chunk','embed','faiss','metadata','validate','publish'])
def test_failed_candidate_preserves_previous_generation(tmp_path,model,monkeypatch,stage):
    first,refs=add(tmp_path);original=core.pointer(tmp_path,'SYN-A')
    row,extracted=report(rid='report2',text='Synthetic beta');refs['report2']=core.report_ref(row)
    def fail(*args,**kwargs):raise RuntimeError('Synthetic failure, not report content')
    extract=lambda:extracted
    if stage=='extract':extract=fail
    if stage=='chunk':monkeypatch.setattr(core,'chunks_from_extraction',fail)
    if stage=='embed':monkeypatch.setattr(core,'vectors_for',fail)
    if stage=='faiss':monkeypatch.setattr(core.faiss,'write_index',fail)
    if stage=='metadata':
        original_write=core.write_file
        def write(path,data):
            if path.name=='metadata.json':fail()
            return original_write(path,data)
        monkeypatch.setattr(core,'write_file',write)
    if stage=='validate':
        original_validate=core.validate_generation
        def validate(root,patient,descriptor):
            if descriptor['id']!=first['generation_id']:fail()
            return original_validate(root,patient,descriptor)
        monkeypatch.setattr(core,'validate_generation',validate)
    if stage=='publish':monkeypatch.setattr(core,'replace_pointer',fail)
    with pytest.raises(Exception):core.add_report(tmp_path,'SYN-A',row,extract,lambda:refs)
    assert core.pointer(tmp_path,'SYN-A')==original
    assert core.load(tmp_path,'SYN-A',refs)['index'].ntotal==1


def test_retrieval_during_build_and_concurrent_patient_writers(tmp_path,model,monkeypatch):
    _,refs=add(tmp_path);entered=threading.Event();release=threading.Event();original=core.vectors_for
    def pause(texts):
        if any('beta' in t for t in texts):entered.set();assert release.wait(10)
        return original(texts)
    monkeypatch.setattr(core,'vectors_for',pause)
    with ThreadPoolExecutor(max_workers=3) as pool:
        job=pool.submit(add,tmp_path,'report2','Synthetic beta','SYN-A',refs)
        assert entered.wait(10)
        assert core.search(tmp_path,'SYN-A','alpha',3,refs)['items'][0]['report_id']=='report1'
        unrelated=pool.submit(add,tmp_path,'reportX','Synthetic gamma','SYN-B')
        assert unrelated.result(timeout=10)[0]['generation_id']
        release.set();job.result()
    monkeypatch.setattr(core,'vectors_for',original)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda n:add(tmp_path,'report'+str(n),'Synthetic '+str(n),'SYN-A',refs),[3,4]))
    assert core.load(tmp_path,'SYN-A',refs)['index'].ntotal==4


def test_cross_process_writers_no_lost_update(tmp_path,model):
    refs={}
    for rid in ['report1','report2']:
        row,_=report(rid=rid,text='Synthetic '+rid);refs[rid]=core.report_ref(row)
    code='''import sys,json,numpy as np
import patient_index as c
root,rid,refs=sys.argv[1:];refs=json.loads(refs);text='Synthetic '+rid
c.vectors_for=lambda texts:np.ones((len(texts),384),dtype='float32')/np.sqrt(384)
r={'patient_id':'SYN-A',**refs[rid]}
e={'patient_id':'SYN-A','document_id':r['sha256'],'pages':[{'page':1,'text':text}]}
c.add_report(root,'SYN-A',r,lambda:e,lambda:refs)
'''
    env={**os.environ,'PYTHONPATH':str(SRC)}
    jobs=[subprocess.Popen([sys.executable,'-B','-c',code,str(tmp_path),rid,json.dumps(refs)],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for rid in refs]
    for job in jobs:
        out,err=job.communicate(timeout=30);assert job.returncode==0,err
    assert core.load(tmp_path,'SYN-A',refs)['index'].ntotal==2


def test_source_revocation_during_embedding_blocks_publication(tmp_path,model,monkeypatch):
    _,refs=add(tmp_path);pointer=core.pointer(tmp_path,'SYN-A');original=core.vectors_for
    def revoked(texts):
        vectors=original(texts);refs.pop('report1');return vectors
    monkeypatch.setattr(core,'vectors_for',revoked)
    with pytest.raises(core.IndexUnavailable,match='source_access_changed'):add(tmp_path,'report2','Synthetic beta',refs=refs)
    assert core.pointer(tmp_path,'SYN-A')==pointer

@pytest.mark.parametrize('patient',['../foreign','a/b','a\\b','', 'x'*65])
def test_traversal_rejected(tmp_path,patient):
    with pytest.raises(core.IndexUnavailable):core.load(tmp_path,patient)

@pytest.mark.parametrize('query,k',[('',3),(' '*2,3),('x'*2001,3),('synthetic',0),('synthetic',11),('synthetic',True)])
def test_invalid_query(tmp_path,query,k):
    with pytest.raises(core.IndexUnavailable,match='invalid_query'):core.search(tmp_path,'SYN-A',query,k,{})


def test_unavailable_model_and_no_results_states(tmp_path,model,monkeypatch):
    _,refs=add(tmp_path)
    def unavailable():raise OSError('offline model missing')
    monkeypatch.setattr(core,'embedding_model',unavailable)
    with pytest.raises(core.IndexUnavailable,match='embedding_unavailable'):core.search(tmp_path,'SYN-A','synthetic',3,refs)
    monkeypatch.setattr(core,'embedding_model',lambda:OfflineModel())
    current=core.load(tmp_path,'SYN-A',refs)
    class NoMatches:
        ntotal=1
        def search(self,*args):return np.array([[0]],dtype='float32'),np.array([[-1]])
    current['index']=NoMatches()
    assert core.search(tmp_path,'SYN-A','synthetic',3,refs,loaded=current)['state']=='no_relevant_evidence'


def test_chunk_boundaries_identity_and_empty_documents(model):
    row,extracted=report(text=' '.join('word'+str(i) for i in range(250)))
    chunks=core.chunks_from_extraction('SYN-A',row,extracted)
    assert [len(c['text'].split()) for c in chunks]==[120,120,60]
    assert chunks[0]['text'].split()[-25:]==chunks[1]['text'].split()[:25]
    assert len({c['chunk_id'] for c in chunks})==3
    foreign=deepcopy(row);foreign['patient_id']='SYN-B'
    assert core.chunk_id('SYN-A','r',row['sha256'],1,0,'x')!=core.chunk_id('SYN-B','r',row['sha256'],1,0,'x')
    extracted['pages'][0]['text']=''
    with pytest.raises(core.IndexUnavailable,match='empty_document'):core.chunks_from_extraction('SYN-A',row,extracted)


def test_first_publication_failure_retry_and_pointer_corruption(tmp_path,model,monkeypatch):
    original=core.replace_pointer
    def failure(*args):raise PermissionError('Synthetic Windows pointer sharing violation')
    monkeypatch.setattr(core,'replace_pointer',failure)
    with pytest.raises(PermissionError):add(tmp_path)
    assert core.pointer(tmp_path,'SYN-A')['current'] is None
    monkeypatch.setattr(core,'replace_pointer',original)
    result,refs=add(tmp_path)
    assert core.load(tmp_path,'SYN-A',refs)['index'].ntotal==1
    path=core.folder(tmp_path,'SYN-A')/'CURRENT.json'
    path.write_bytes(b'{"schema_version":1,"schema_version":2}')
    with pytest.raises(core.IndexUnavailable):core.load(tmp_path,'SYN-A',refs)


def test_incompatible_embedding_dimension_and_nonfinite(tmp_path,model,monkeypatch):
    class BadModel:
        def encode(self,texts,**kwargs):return np.zeros((len(texts),12),dtype='float32')
    monkeypatch.setattr(core,'embedding_model',lambda:BadModel())
    with pytest.raises(core.IndexUnavailable,match='embedding_incompatible'):add(tmp_path)
    assert core.pointer(tmp_path,'SYN-A')['current'] is None


def test_relative_cwd_and_reader_retains_selected_generation(tmp_path,model,monkeypatch):
    root=tmp_path/'storage';_,refs=add(root);selected=core.load(root,'SYN-A',refs)
    elsewhere=tmp_path/'different';elsewhere.mkdir();monkeypatch.chdir(elsewhere)
    add(root,'report2','Synthetic beta',refs=refs)
    old=core.search(root,'SYN-A','synthetic',3,refs,loaded=selected)
    new=core.search(root,'SYN-A','synthetic',3,refs)
    assert len(old['items'])==1 and len(new['items'])==2 and old['generation_id']!=new['generation_id']


def test_configured_relative_root_is_project_anchored_across_process_cwd(tmp_path):
    backend=Path(__file__).resolve().parents[1]
    code='from app.config import settings,PROJECT_ROOT; import pipeline_lock; assert settings.rag_root==PROJECT_ROOT/"synthetic_relative_root"; assert pipeline_lock.RAG_ROOT==settings.rag_root; print("relative-root-stable")'
    env={**os.environ,'PYTHONPATH':str(backend)+os.pathsep+str(SRC),'LIFORA_RAG_ROOT':'synthetic_relative_root'}
    for cwd in [tmp_path,backend]:
        process=subprocess.run([sys.executable,'-B','-c',code],env=env,cwd=cwd,capture_output=True,text=True,timeout=30)
        assert process.returncode==0,process.stderr
        assert process.stdout.strip()=='relative-root-stable'
    with pytest.raises(core.IndexUnavailable,match='absolute_storage_root_required'):core.load('relative','SYN-A')
