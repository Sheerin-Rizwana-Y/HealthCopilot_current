"""No database, training, dataset or external request. Actual reviewed artifacts only."""
import ast
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from app.services import research_models as models

UNITS=['g']*3+['deg/s']*3

def window():return [[0.,0.,1.,0.,0.,0.] for _ in range(400)]


def test_real_artifacts_load_and_infer():
    result=models.infer(window(),models.CHANNELS,200,UNITS,enabled=True)
    assert result['state']=='available',result
    assert set(result['models'])=={'random_forest','cnn_lstm'}
    for value in result['models'].values():
        assert value['state']=='available' and value['output_shape']==[1] and not value['alert_eligible']
        assert 0<=value['fall_probability']<=1
    _,checkpoint=models.load('cnn_lstm');assert checkpoint['data_source']=='sisfall'


@pytest.mark.parametrize('change,state',[
 ({'samples':[]},'insufficient_samples'),({'samples':window()[:-1]},'insufficient_samples'),
 ({'sampling_rate':100},'input_contract_mismatch'),({'channels':list(reversed(models.CHANNELS))},'input_contract_mismatch'),
 ({'units':['raw']*6},'input_contract_mismatch'),({'samples':[[0.]*5]*400},'input_contract_mismatch'),
 ({'samples':[[float('nan')]*6]*400},'invalid_samples'),({'samples':[[True]*6]*400},'input_contract_mismatch'),
 ({'samples':[[10**400]*6]*400},'invalid_samples')])
def test_invalid_contract(change,state):
    args={'samples':window(),'channels':models.CHANNELS,'sampling_rate':200,'units':UNITS,**change}
    assert models.infer(**args,enabled=True)['state']==state


def test_preprocessing_matches_original_training_functions():
    # Compile just the pure function, never execute the source's top-level dataset/training loop.
    path=models.DIRECTORY/'preprocess_sisfall.py'
    tree=ast.parse(path.read_text(encoding='utf-8-sig'))
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='extract_window_features')
    scope={'pd':pd,'np':np,'WINDOW_SIZE':400};exec(compile(ast.Module(body=[function],type_ignores=[]),str(path),'exec'),scope)
    values=np.random.default_rng(19).normal(size=(400,6))
    frame=pd.DataFrame({'acc_mag':np.linalg.norm(values[:,:3],axis=1),'gyro_mag':np.linalg.norm(values[:,3:],axis=1)})
    expected=scope['extract_window_features'](frame)[models.FEATURES].iloc[0].to_numpy()
    np.testing.assert_allclose(models.rf_features(values),expected)
    # Training normalize() contract is float32 channel-first z-score, same as backend.
    import sys
    sys.path.insert(0,str(models.DIRECTORY/'research/cnn_lstm'))
    import data_pipeline
    _,checkpoint=models.load('cnn_lstm')
    mean=np.asarray(checkpoint['normalization']['mean'],dtype=np.float32);std=np.asarray(checkpoint['normalization']['std'],dtype=np.float32)
    x=values.T.astype(np.float32)
    np.testing.assert_array_equal((x-mean[:,None])/std[:,None],data_pipeline.normalize(x,mean,std))


@pytest.mark.parametrize('reason',['artifact_unavailable','artifact_untrusted','contract_incompatible','dependency_unavailable'])
def test_no_fabricated_prediction_on_failure(monkeypatch,reason):
    monkeypatch.setattr(models,'load',lambda kind:(_ for _ in ()).throw(models.ModelUnavailable(reason)))
    result=models.infer(window(),models.CHANNELS,200,UNITS,enabled=True)
    assert result['state']=='partial_or_unavailable'
    assert all(r['state']=='model_unavailable' and 'fall_probability' not in r for r in result['models'].values())


def test_artifact_trust_check_and_missing_path(monkeypatch,tmp_path):
    monkeypatch.setattr(models,'DIRECTORY',tmp_path)
    with pytest.raises(models.ModelUnavailable,match='artifact_unavailable'):models.artifact('random_forest')
    (tmp_path/'fall_detection_rf.joblib').write_bytes(b'untrusted serialized bytes')
    with pytest.raises(models.ModelUnavailable,match='artifact_untrusted'):models.artifact('random_forest')


def test_busy_and_disabled_never_load(monkeypatch):
    monkeypatch.setattr(models,'load',lambda kind:pytest.fail('Must not load'))
    assert models.infer(window(),models.CHANNELS,200,UNITS)['state']=='disabled'
    models._GATE.acquire()
    try:assert models.infer(window(),models.CHANNELS,200,UNITS,enabled=True)['state']=='busy'
    finally:models._GATE.release()
