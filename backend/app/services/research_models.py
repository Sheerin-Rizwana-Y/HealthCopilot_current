"""Fixed, provenance-pinned research artifacts. Never connected to emergency processing."""
from pathlib import Path
from functools import lru_cache
from threading import BoundedSemaphore
import hashlib
import importlib.util
import time

ROOT = Path(__file__).resolve().parents[3]
DIRECTORY = ROOT / 'ml-model/fall_detection'
CHANNELS = ['adxl_x','adxl_y','adxl_z','gyro_x','gyro_y','gyro_z']
FEATURES = ['acc_mean','acc_std','acc_min','acc_max','acc_range','gyro_mean','gyro_std','gyro_max']
ARTIFACTS = {
 'random_forest': ('fall_detection_rf.joblib','f9499adccc1b0ca75898f111afa253c5672a6990ff9466ca8af86004cb30fa51'),
 'cnn_lstm': ('research/cnn_lstm/artifacts/cnn_lstm_fall_detector.pt','0d68eaa6410d9610fecc19f0fff26cca8460b13694d2f3d700fe2056a4ad35b6')}
_GATE = BoundedSemaphore(1)
_STATUS = {}

class ModelUnavailable(Exception):
    pass


def artifact(kind):
    relative, expected = ARTIFACTS[kind]
    path = DIRECTORY / relative
    if path.resolve() != path or not path.is_file():raise ModelUnavailable('artifact_unavailable')
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:raise ModelUnavailable('artifact_untrusted')
    return path


@lru_cache(maxsize=2)
def load(kind):
    path=artifact(kind)
    import io
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=ARTIFACTS[kind][1]:raise ModelUnavailable('artifact_untrusted')
    source=io.BytesIO(data)
    if kind=='random_forest':
        # Only the reviewed git-tracked artifact with the exact pinned digest is deserialized.
        import joblib
        import warnings
        from sklearn.exceptions import InconsistentVersionWarning
        with warnings.catch_warnings():
            warnings.simplefilter('error', InconsistentVersionWarning)
            package=joblib.load(source)
        model=package['model']
        if (package['feature_columns']!=FEATURES or package['window_size']!=400 or package['sampling_rate']!=200
            or list(model.feature_names_in_)!=FEATURES or model.n_features_in_!=8 or list(model.classes_)!=[0,1]):
            raise ModelUnavailable('contract_incompatible')
        model.n_jobs=1  # Bound execution; does not change trees, features or decision rule.
        return model,None
    import torch
    # Existing architecture only, uniquely named to avoid generic `model` module collisions.
    spec=importlib.util.spec_from_file_location('lifora_research_cnn', DIRECTORY/'research/cnn_lstm/model.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    model,checkpoint=module.load_checkpoint(source,device='cpu') # weights_only=True
    import numpy as np
    mean=np.asarray(checkpoint['normalization']['mean'],dtype=np.float32)
    std=np.asarray(checkpoint['normalization']['std'],dtype=np.float32)
    if (checkpoint['channels']!=CHANNELS or checkpoint['window_size']!=400 or checkpoint['sampling_rate']!=200
        or checkpoint['label_map']!={'0':'adl','1':'fall'} or checkpoint['data_source']!='sisfall'
        or mean.shape!=(6,) or std.shape!=(6,) or not np.isfinite(mean).all() or not np.isfinite(std).all()
        or (std<=0).any() or not 0<=checkpoint['threshold']<=1):raise ModelUnavailable('contract_incompatible')
    return model,checkpoint


def validate_window(samples,channels,sampling_rate,units):
    import numpy as np
    if channels!=CHANNELS or sampling_rate!=200 or units!=['g','g','g','deg/s','deg/s','deg/s']:
        raise ModelUnavailable('input_contract_mismatch')
    if len(samples)<400:raise ModelUnavailable('insufficient_samples')
    # No resampling, inferred missing signals, boolean values or implicit unit conversion.
    if len(samples)!=400 or any(len(row)!=6 or any(type(x) not in (int,float) for x in row) for row in samples):
        raise ModelUnavailable('input_contract_mismatch')
    array=np.asarray(samples,dtype=np.float64)
    if not np.isfinite(array).all():raise ModelUnavailable('invalid_samples')
    return array


def rf_features(window):
    import numpy as np
    acc=np.sqrt((window[:,:3]**2).sum(axis=1));gyro=np.sqrt((window[:,3:]**2).sum(axis=1))
    # pandas training std uses ddof=1. Physical units already supplied.
    return [acc.mean(),acc.std(ddof=1),acc.min(),acc.max(),acc.max()-acc.min(),gyro.mean(),gyro.std(ddof=1),gyro.max()]


def infer(samples,channels,sampling_rate,units,*,enabled=False):
    if not enabled:return {'state':'disabled','alert_eligible':False,'models':{}}
    try:window=validate_window(samples,channels,sampling_rate,units)
    except (ModelUnavailable,ValueError,TypeError,OverflowError) as exc:
        return {'state':str(exc) if isinstance(exc,ModelUnavailable) else 'invalid_samples','alert_eligible':False,'models':{}}
    if not _GATE.acquire(blocking=False):return {'state':'busy','alert_eligible':False,'models':{}}
    try:
        results={}
        for kind in ARTIFACTS:
            started=time.perf_counter()
            try:
                model,checkpoint=load(kind)
                if kind=='random_forest':
                    import pandas as pd
                    frame=pd.DataFrame([rf_features(window)],columns=FEATURES)
                    probability=float(model.predict_proba(frame)[0,1]);label='fall' if int(model.predict(frame)[0]) else 'adl'
                    threshold=0.5
                else:
                    import numpy as np
                    import torch
                    x=window.T.astype(np.float32)
                    mean=np.asarray(checkpoint['normalization']['mean'],dtype=np.float32)[:,None]
                    std=np.asarray(checkpoint['normalization']['std'],dtype=np.float32)[:,None]
                    with torch.inference_mode():output=torch.sigmoid(model(torch.from_numpy(((x-mean)/std)[None])))
                    if tuple(output.shape)!=(1,):raise ModelUnavailable('output_incompatible')
                    probability=float(output[0]);threshold=checkpoint['threshold'];label='fall' if probability>=threshold else 'adl'
                if not 0<=probability<=1:raise ModelUnavailable('output_incompatible')
                _STATUS[kind]={'runtime_state':'inference_passed','loads_successfully':True,'actual_inference_passed':True}
                results[kind]={'state':'available','label':label,'fall_probability':probability,'threshold':threshold,
                    'artifact_sha256':ARTIFACTS[kind][1],'latency_seconds':time.perf_counter()-started,
                    'experimental':True,'alert_eligible':False,'output_shape':[1]}
            except Exception as exc:
                _STATUS[kind]={'runtime_state':'unavailable','actual_inference_passed':False}
                results[kind]={'state':'model_unavailable','reason':str(exc) if isinstance(exc,ModelUnavailable) else 'load_or_inference_failed','alert_eligible':False}
        return {'state':'available' if all(x['state']=='available' for x in results.values()) else 'partial_or_unavailable',
            'alert_eligible':False,'models':results,'limitation':'Research outputs, not clinical confidence or emergency decisions; independent models, no fusion.'}
    finally:_GATE.release()


def diagnostics():
    import importlib.util
    return {'research_enabled_by_default':False,'emergency_connected':False,
        'contract':{'samples':400,'sampling_rate_hz':200,'channels':CHANNELS,'units':['g']*3+['deg/s']*3,'rf_features':FEATURES},
        'models':{kind:{'artifact_available':(DIRECTORY/path).is_file(),'dependency_available':importlib.util.find_spec('torch' if kind=='cnn_lstm' else 'sklearn') is not None,
            'artifact_sha256':digest,'runtime_state':'not_probed',**_STATUS.get(kind,{}),'backend_adapter':True,'alert_eligible':False} for kind,(path,digest) in ARTIFACTS.items()},
        'relationship':'CNN and LSTM are sequential in one model; Random Forest is independent. No ensemble.',
        'evaluation':'Existing reports only; no independently recomputed performance in PR19.'}


def main():
    import json
    samples=[[0.,0.,1.,0.,0.,0.] for _ in range(400)]
    result=infer(samples,CHANNELS,200,['g']*3+['deg/s']*3,enabled=True)
    print(json.dumps({'synthetic_smoke_only':True,**result},indent=2))
    return 0 if result['state']=='available' else 1

if __name__=='__main__':raise SystemExit(main())
