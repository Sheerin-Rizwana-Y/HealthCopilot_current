"""Patient index generations on trusted single-host storage; JSON only, never pickle."""
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import os
import re
import time
import uuid
import faiss
import numpy as np
from filelock import FileLock

MODEL_NAME='sentence-transformers/all-MiniLM-L6-v2'
DIMENSION=384
CONFIG={'model_name':MODEL_NAME,'dimension':DIMENSION,'metric':'inner_product','normalized':True,
        'chunker':{'words':120,'overlap':25,'version':1}}
MAX_CHUNKS=100000
MAX_BYTES=256*1024*1024

class IndexUnavailable(ValueError):
    def __init__(self,code='integrity_failed'):
        self.code=code
        super().__init__('Patient retrieval unavailable: '+code)


def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',value):
        raise IndexUnavailable('invalid_identifier')
    return value


def safe(root,*parts):
    root=Path(root)
    if not root.is_absolute():raise IndexUnavailable("absolute_storage_root_required")
    root=root.resolve()
    path=root.joinpath(*parts)
    if path.resolve()!=path or not path.is_relative_to(root):raise IndexUnavailable('unsafe_storage')
    return path


def folder(root,patient):return safe(root,'embeddings','patients',identifier(patient))


def digest(data):return hashlib.sha256(data).hexdigest()


def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')


def json_read(path):
    if path.stat().st_size>MAX_BYTES:raise IndexUnavailable('capacity')
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise IndexUnavailable('duplicate_json_key')
            result[key]=value
        return result
    return json.loads(path.read_bytes(),object_pairs_hook=pairs)


def write_file(path,data):
    with path.open('xb') as stream:
        stream.write(data);stream.flush();os.fsync(stream.fileno())


def chunk_id(patient,report,sha,page,ordinal,text):
    return digest(encoded([patient,report,sha,CONFIG,page,ordinal,digest(text.encode('utf-8'))]))


def chunks_from_extraction(patient,report,extracted):
    from chunk_documents import chunk_text
    if extracted.get('patient_id')!=patient or extracted.get('document_id')!=report['sha256']:
        raise IndexUnavailable('extraction_mismatch')
    pages=extracted.get('pages')
    if not isinstance(pages,list) or not pages or len(pages)!=report['page_count']:
        raise IndexUnavailable('extraction_mismatch')
    chunks=[]
    for number,page in enumerate(pages,1):
        if page.get('page')!=number or not isinstance(page.get('text'),str):raise IndexUnavailable('extraction_mismatch')
        for ordinal,text in enumerate(chunk_text(page['text'])):
            chunks.append({'patient_id':patient,'report_id':report['report_id'],'document_id':report['sha256'],
                'chunk_id':chunk_id(patient,report['report_id'],report['sha256'],number,ordinal,text),
                'page':number,'ordinal':ordinal,'text':text,'source_file':report['original_filename']})
    if not chunks:raise IndexUnavailable('empty_document')
    return chunks


def report_ref(row):
    identifier(row['report_id'])
    if not re.fullmatch('[a-f0-9]{64}',row.get('sha256','')):raise IndexUnavailable('report_identity_missing')
    name=row.get('original_filename')
    if not isinstance(name,str) or not name or len(name)>255 or '/' in name or '\\' in name:
        raise IndexUnavailable('report_reference_invalid')
    if type(row.get('page_count')) is not int or row['page_count']<1:raise IndexUnavailable('report_reference_invalid')
    return {k:row[k] for k in ['report_id','sha256','original_filename','page_count']}


def authorized(metadata,registry):
    return all(registry.get(rid)==ref for rid,ref in metadata['reports'].items())


def validate_generation(root,patient,descriptor):
    try:
        generation=descriptor['id']
        if not re.fullmatch('[a-f0-9]{32}',generation):raise IndexUnavailable()
        base=safe(folder(root,patient),'generations',generation)
        manifest_path=safe(base,'manifest.json')
        if manifest_path.stat().st_size>MAX_BYTES:raise IndexUnavailable('capacity')
        if digest(manifest_path.read_bytes())!=descriptor['sha256']:raise IndexUnavailable('checksum_failed')
        manifest=json_read(manifest_path)
        if manifest.get('schema_version')!=1 or manifest.get('generation_id')!=generation or manifest.get('patient_id')!=patient:
            raise IndexUnavailable('identity_mismatch')
        if manifest.get('embedding')!=CONFIG:raise IndexUnavailable('model_incompatible')
        datetime.fromisoformat(manifest['created_at'])
        meta_path=safe(base,'metadata.json');index_path=safe(base,'index.faiss')
        if any(p.stat().st_size>MAX_BYTES for p in [meta_path,index_path]):raise IndexUnavailable('capacity')
        if digest(meta_path.read_bytes())!=manifest['metadata_sha256'] or digest(index_path.read_bytes())!=manifest['index_sha256']:
            raise IndexUnavailable('checksum_failed')
        metadata=json_read(meta_path)
        if metadata.get('patient_id')!=patient or metadata.get('generation_id')!=generation:raise IndexUnavailable('identity_mismatch')
        chunks=metadata['chunks'];reports=metadata['reports']
        if not isinstance(chunks,list) or len(chunks)>MAX_CHUNKS or not isinstance(reports,dict):raise IndexUnavailable('capacity')
        if any(report_ref(ref)!=ref or ref['report_id']!=rid for rid,ref in reports.items()):raise IndexUnavailable('report_reference_invalid')
        seen=set();positions={};members=set()
        for c in chunks:
            ref=reports.get(c['report_id'])
            if not ref or c['patient_id']!=patient or c['document_id']!=ref['sha256'] or c['source_file']!=ref['original_filename']:
                raise IndexUnavailable('mapping_mismatch')
            if type(c['page']) is not int or not 1<=c['page']<=ref['page_count'] or type(c['ordinal']) is not int or c['ordinal']<0:
                raise IndexUnavailable('mapping_mismatch')
            if not isinstance(c['text'],str) or not c['text'].strip():raise IndexUnavailable('mapping_mismatch')
            expected=chunk_id(patient,c['report_id'],c['document_id'],c['page'],c['ordinal'],c['text'])
            key=(c['report_id'],c['page']);ordinal=positions.get(key,0)
            if expected!=c['chunk_id'] or expected in seen or c['ordinal']!=ordinal:raise IndexUnavailable('duplicate_mapping')
            positions[key]=ordinal+1;seen.add(expected);members.add(c['report_id'])
        if members!=set(reports):raise IndexUnavailable('mapping_mismatch')
        index=faiss.read_index(str(index_path))
        if not isinstance(index,faiss.IndexFlatIP) or index.d!=DIMENSION or index.ntotal!=len(chunks) or index.ntotal!=manifest['vector_count']:
            raise IndexUnavailable('vector_mismatch')
        if index.ntotal:
            vectors=index.reconstruct_n(0,index.ntotal)
            if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors,axis=1),1,atol=1e-4):raise IndexUnavailable('vector_mismatch')
        return {'index':index,'metadata':metadata,'descriptor':descriptor,'recovered':False}
    except IndexUnavailable:raise
    except Exception:raise IndexUnavailable('integrity_failed') from None


def pointer(root,patient):
    base=folder(root,patient);path=safe(base,'CURRENT.json')
    if not path.exists():
        if any(safe(base,n).exists() for n in ['index.faiss','metadata.json','index.pkl','.publication-pending']):
            raise IndexUnavailable('legacy_import_required')
        if safe(base,'generations').exists():raise IndexUnavailable('pointer_missing')
        return None
    try:
        value=json_read(path)
        if value['schema_version']!=1 or value['patient_id']!=patient or 'current' not in value or 'previous' not in value:raise IndexUnavailable()
        if value['current'] is None and value['previous'] is not None:raise IndexUnavailable()
        return value
    except IndexUnavailable:raise
    except Exception:raise IndexUnavailable('pointer_invalid') from None


def load(root,patient,registry=None):
    published=pointer(root,patient)
    if published is None or published['current'] is None:return None
    failure=None
    for number,descriptor in enumerate([published['current'],published['previous']]):
        if descriptor is None:continue
        try:
            result=validate_generation(root,patient,descriptor)
            if registry is not None and not authorized(result['metadata'],registry):raise IndexUnavailable('source_access_changed')
            result['recovered']=number==1
            return result
        except IndexUnavailable as exc:failure=exc
    raise failure or IndexUnavailable()


@lru_cache(maxsize=1)
def embedding_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME,local_files_only=True)


def vectors_for(texts):
    try:
        result=np.ascontiguousarray(embedding_model().encode(texts,convert_to_numpy=True,normalize_embeddings=True,show_progress_bar=False),dtype='float32')
    except Exception:raise IndexUnavailable('embedding_unavailable') from None
    if result.shape!=(len(texts),DIMENSION) or not np.isfinite(result).all() or not np.allclose(np.linalg.norm(result,axis=1),1,atol=1e-4):
        raise IndexUnavailable('embedding_incompatible')
    return result


def replace_pointer(source,target):
    for attempt in range(3):
        try:os.replace(source,target);return
        except PermissionError:
            if attempt==2:raise IndexUnavailable('publication_blocked') from None
            time.sleep(0.02)


def publish(root,patient,chunks,reports,previous=None,before_publish=None):
    """Caller holds the patient writer lock. Failed candidates are retained, never served."""
    if len(chunks)>MAX_CHUNKS:raise IndexUnavailable('capacity')
    generation=uuid.uuid4().hex;base=safe(folder(root,patient),'generations',generation)
    base.mkdir(parents=True,exist_ok=False)
    index=faiss.IndexFlatIP(DIMENSION)
    if chunks:index.add(vectors_for([c['text'] for c in chunks]))
    index_path=safe(base,'index.faiss');faiss.write_index(index,str(index_path))
    with index_path.open('r+b') as stream:stream.flush();os.fsync(stream.fileno())
    metadata={'patient_id':patient,'generation_id':generation,'reports':reports,'chunks':chunks}
    write_file(safe(base,'metadata.json'),encoded(metadata))
    manifest={'schema_version':1,'patient_id':patient,'generation_id':generation,'created_at':datetime.now(timezone.utc).isoformat(),
        'embedding':CONFIG,'vector_count':len(chunks),'index_sha256':digest(index_path.read_bytes()),
        'metadata_sha256':digest(safe(base,'metadata.json').read_bytes())}
    content=encoded(manifest);write_file(safe(base,'manifest.json'),content)
    descriptor={'id':generation,'sha256':digest(content)}
    validate_generation(root,patient,descriptor)
    if before_publish is not None:before_publish()
    publication={'schema_version':1,'patient_id':patient,'current':descriptor,'previous':previous}
    temp=safe(folder(root,patient),'.pointer-'+uuid.uuid4().hex+'.tmp')
    write_file(temp,encoded(publication));replace_pointer(temp,safe(folder(root,patient),'CURRENT.json'))
    return descriptor


def add_report(root,patient,report,extract,registry):
    """Trusted registry callback is reread under the cross-process patient writer lock."""
    base=folder(root,patient);base.mkdir(parents=True,exist_ok=True)
    with FileLock(str(safe(base,'.pipeline.lock')),timeout=30):
        current_registry=registry();ref=report_ref(report)
        if report.get('patient_id')!=patient or current_registry.get(ref['report_id'])!=ref:raise IndexUnavailable('source_access_changed')
        published=pointer(root,patient)
        if published is None:
            write_file(safe(base,'CURRENT.json'),encoded({'schema_version':1,'patient_id':patient,'current':None,'previous':None}))
        prior=load(root,patient,current_registry)
        if prior and prior['metadata']['reports'].get(ref['report_id'])==ref:
            return {'generation_id':prior['descriptor']['id'],'reconciled':True,'recovered':prior['recovered']}
        chunks=list(prior['metadata']['chunks']) if prior else []
        refs=dict(prior['metadata']['reports']) if prior else {}
        chunks.extend(chunks_from_extraction(patient,report,extract()));refs[ref['report_id']]=ref
        def check_sources():
            fresh=registry()
            if not all(fresh.get(rid)==value for rid,value in refs.items()):raise IndexUnavailable('source_access_changed')
        check_sources()
        descriptor=publish(root,patient,chunks,refs,prior['descriptor'] if prior else None,check_sources)
        return {'generation_id':descriptor['id'],'reconciled':False,'recovered':False}


def search(root,patient,query,top_k,registry,*,loaded=None):
    identifier(patient)
    if not isinstance(query,str) or not query.strip() or len(query)>2000 or type(top_k) is not int or not 1<=top_k<=10:
        raise IndexUnavailable('invalid_query')
    current=loaded if loaded is not None else load(root,patient,registry)
    if current is None:return {'state':'no_indexed_documents','generation_id':None,'recovered':False,'items':[]}
    index=current['index'];generation=current['descriptor']['id']
    if not index.ntotal:return {'state':'no_indexed_documents','generation_id':generation,'recovered':current['recovered'],'items':[]}
    vector=vectors_for([query]);scores,indices=index.search(vector,min(top_k,index.ntotal))
    results=[]
    for score,idx in zip(scores[0],indices[0]):
        if idx<0:continue
        chunk=current['metadata']['chunks'][int(idx)]
        results.append({**chunk,'score':float(score),'generation_id':generation})
    return {'state':'success' if results else 'no_relevant_evidence','generation_id':generation,'recovered':current['recovered'],'items':results}
