"""Run separately: python -m app.report_worker. Never launches API startup hooks."""
from __future__ import annotations

import logging
import time

from fastapi import HTTPException
from filelock import FileLock, Timeout
from pymongo import ReturnDocument

from .config import settings
from .database import db
from .services.rag_service import index_report
from .services.reports import now, report_path, require_queue_index

logger = logging.getLogger(__name__)


def recover_interrupted(collection):
    # Only call under the process-wide worker lock, after the previous worker has exited.
    collection.update_many({"index_status": {"$in": ["processing", "indexing"]}}, {
        "$set": {"index_status": "queued", "updated_at": now()},
        "$unset": {"index_error": "", "index_output_tail": "", "error_code": ""},
    })


def process_one(collection, indexer=index_report):
    record = collection.find_one_and_update({"index_status": "queued"}, {
        "$set": {"index_status": "processing", "processing_started_at": now(), "updated_at": now()},
        "$inc": {"attempts": 1},
    }, sort=[("created_at", 1)], return_document=ReturnDocument.AFTER)
    if record is None:
        return False
    try:
        path = report_path(record)
        result = indexer(path, record["patient_id"], cached_extraction=record.get("extraction_cached", False), report_record=record, collection=collection)
    except Exception as exc:
        code = "file_unavailable" if isinstance(exc, HTTPException) and exc.status_code == 404 else "indexing_failed"
        collection.update_one({"_id": record["_id"], "index_status": "processing"}, {
            "$set": {"index_status": "failed", "error_code": code, "updated_at": now()},
            "$unset": {"index_error": "", "index_output_tail": ""},
        })
        logger.warning("Report processing failed (%s)", code)
    else:
        collection.update_one({"_id": record["_id"], "index_status": "processing"}, {
            "$set": {"index_status": "indexed", "indexed_at": now(), "updated_at": now(),
                     **({"index_generation": result["generation_id"]} if isinstance(result, dict) and result.get("generation_id") else {})},
            "$unset": {"error_code": "", "index_error": "", "index_output_tail": ""},
        })
    return True


def run():
    try:
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        with FileLock(str(settings.upload_dir / ".report-worker.lock"), timeout=0):
            require_queue_index(db.reports)
            recover_interrupted(db.reports)
            logger.info("Report worker started")
            while True:
                if not process_one(db.reports):
                    time.sleep(settings.report_worker_poll_seconds)
    except Timeout:
        logger.error("Another report worker owns this storage directory")
        return 1
    except KeyboardInterrupt:
        return 0
    except Exception:
        # Database errors may embed document values. Never emit raw exceptions.
        logger.error("Report worker stopped; check database availability and migration readiness")
        return 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(run())
