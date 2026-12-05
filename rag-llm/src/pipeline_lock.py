"""Shared local filesystem lock for worker, CLI stages and patient retrieval."""
import inspect
import os
import re
from functools import lru_cache, wraps
from pathlib import Path

from filelock import FileLock

RAG_ROOT = Path(os.getenv("LIFORA_RAG_ROOT", str(Path(__file__).resolve().parents[1]))).resolve()


@lru_cache(maxsize=128)
def patient_lock(patient_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", patient_id):
        raise ValueError("Invalid patient identifier")
    folder = RAG_ROOT / "embeddings" / "patients" / patient_id
    folder.mkdir(parents=True, exist_ok=True)
    return FileLock(str(folder / ".pipeline.lock"), timeout=30)


def locked_patient(function):
    signature = inspect.signature(function)

    @wraps(function)
    def wrapper(*args, **kwargs):
        patient_id = signature.bind(*args, **kwargs).arguments["patient_id"]
        with patient_lock(patient_id):
            return function(*args, **kwargs)
    return wrapper
