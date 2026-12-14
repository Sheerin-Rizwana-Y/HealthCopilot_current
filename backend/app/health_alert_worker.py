"""Opt-in standalone routine worker. Never starts FastAPI or emergency hooks."""
import argparse,logging,signal,threading
from .config import settings
from . import health_alert_store as store
from .health_alert_evaluator import evaluate_once
from .health_alert_delivery import deliver_once

def run(once=False):
    if not settings.routine_alert_worker_enabled:
        print('Routine worker disabled; enable only after approved deployment.')
        return 2
    stop=threading.Event()
    def shutdown(*args):stop.set()
    signal.signal(signal.SIGINT,shutdown)
    if hasattr(signal,'SIGTERM'):signal.signal(signal.SIGTERM,shutdown)
    try:
        while not stop.is_set():
            evaluate_once();deliver_once()
            if once:break
            stop.wait(settings.routine_alert_interval_seconds)
    except Exception:
        logging.error('Routine worker unavailable; inspect sanitized operational status')
        return 1
    finally:
        try:store.db.alert_worker_state.update_one({'_id':'operational'},{'$set':{'state':'stopped'}},upsert=True)
        except Exception:pass
    return 0

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--once',action='store_true')
    args=parser.parse_args();raise SystemExit(run(args.once))
