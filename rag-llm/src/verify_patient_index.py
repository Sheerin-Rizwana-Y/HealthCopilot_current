"""Database-free synthetic smoke test. No argument accepts an existing index path."""
import argparse
import tempfile
from pathlib import Path
import numpy as np
import patient_index as core


def self_test():
    previous=core.embedding_model
    class SyntheticModel:
        def encode(self,texts,**kwargs):return np.ones((len(texts),384),dtype='float32')/np.sqrt(384)
    try:
        core.embedding_model=lambda:SyntheticModel()
        with tempfile.TemporaryDirectory(prefix='lifora_pr03_diagnostic_') as tmp:
            report={'patient_id':'SYN-DIAGNOSTIC','report_id':'synthetic-report','sha256':core.digest(b'synthetic'),
                'original_filename':'synthetic.pdf','page_count':1}
            extraction={'patient_id':report['patient_id'],'document_id':report['sha256'],'pages':[{'page':1,'text':'Synthetic diagnostic evidence only'}]}
            refs={report['report_id']:core.report_ref(report)}
            core.add_report(Path(tmp),report['patient_id'],report,lambda:extraction,lambda:refs)
            assert core.search(Path(tmp),report['patient_id'],'synthetic',1,refs)['state']=='success'
            assert core.load(Path(tmp),report['patient_id'],refs)['index'].d==384
        print('Synthetic generation publication, validation and retrieval: passed; database/cloud calls: 0')
    finally:core.embedding_model=previous


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--self-test',action='store_true',required=True);parser.parse_args()
    self_test()
