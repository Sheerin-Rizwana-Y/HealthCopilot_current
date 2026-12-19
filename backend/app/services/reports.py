"""Private durable report storage. No report contents or exception details in logs/API."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from ..config import settings
from ..serialization import serialize_document

CATEGORIES = {"general", "laboratory", "discharge", "prescription", "imaging", "other"}
ERROR_MESSAGES = {
    "indexing_failed": "Indexing failed. The stored report is still available. You can retry processing.",
    "file_unavailable": "The stored report is unavailable. Contact an administrator.",
}
INDEX_NAME = "report_patient_digest_unique"
_pdf_parse_lock = threading.Lock()


def now():
    return datetime.now(timezone.utc)


def public_report(record):
    fields = ("report_id", "patient_id", "original_filename", "page_count", "byte_size", "created_at",
              "index_status", "indexed_at", "processing_started_at", "updated_at", "attempts", "category",
              "uploader_name", "uploader_role")
    result = serialize_document({key: record[key] for key in fields if key in record})
    if record.get("index_status") == "indexing":
        result["index_status"] = "queued"
    if record.get("index_status") == "failed":
        result["index_error"] = ERROR_MESSAGES.get(record.get("error_code"), ERROR_MESSAGES["indexing_failed"])
    return result


def require_queue_index(collection):
    info = collection.index_information().get(INDEX_NAME, {})
    if (not info.get("unique") or list(info.get("key", [])) != [("patient_id", 1), ("sha256", 1)]
            or info.get("partialFilterExpression") != {"sha256": {"$type": "string"}}):
        raise HTTPException(503, "Report processing setup is incomplete. An administrator must apply the report migration.")


def report_path(record):
    """Legacy files remain supported, but must belong to this patient's upload directory."""
    patient_id = record.get("patient_id", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", patient_id):
        raise HTTPException(404, "Report file is unavailable")
    try:
        root = settings.upload_dir.resolve()
        patient_root = (root / patient_id).resolve()
        path = Path(record.get("local_path", "")).resolve()
        if patient_root != root / patient_id or not path.is_relative_to(patient_root) or not path.is_file():
            raise HTTPException(404, "Report file is unavailable")
        return path
    except (OSError, ValueError) as exc:
        raise HTTPException(404, "Report file is unavailable") from exc


def write_durable(path, content):
    with path.open("xb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def store_report(collection, patient_id, patient, user, file, category="general"):
    require_queue_index(collection)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", patient_id):
        raise HTTPException(422, "Invalid patient identifier")
    if category not in CATEGORIES:
        raise HTTPException(422, "Invalid report category")
    original = (file.filename or "").replace("\\", "/").split("/")[-1]
    if not original.lower().endswith(".pdf") or file.content_type not in {"application/pdf", "application/octet-stream", None}:
        raise HTTPException(415, "Only PDF uploads are supported")
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", original[:-4])[:110].strip(".") or "report"
    filename += ".pdf"
    content = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "PDF exceeds the upload size limit")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(415, "Uploaded file does not have a PDF signature")
    digest = hashlib.sha256(content).hexdigest()
    existing = collection.find_one({"patient_id": patient_id, "sha256": digest})
    if existing:
        return {"report": public_report(existing), "message": "This report is already stored. Use Retry if processing failed."}
    try:
        # PyMuPDF's process-global state must not be used by concurrent API threads.
        with _pdf_parse_lock, pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass or not len(document):
                raise HTTPException(422, "Encrypted or empty PDFs are not supported")
            pages = [{"page": i + 1, "text": page.get_text("text", sort=True).strip()} for i, page in enumerate(document)]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "PDF could not be parsed") from exc
    text = "\n".join(page["text"] for page in pages)
    if not text.strip():
        raise HTTPException(422, "No selectable text found. OCR is not supported.")
    if not settings.allow_real_report_uploads and (patient_id != "demo_patient" or
            "SYNTHETIC MEDICAL REPORT - TEST ONLY" not in text or "Patient: Demo Patient" not in text):
        raise HTTPException(403, "Synthetic-only upload mode is enabled.")

    report_id = uuid.uuid4().hex
    try:
        # Resolve existing parents, not paths being concurrently created (Windows).
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        root = settings.upload_dir.resolve()
        patient_directory = root / patient_id
        patient_directory.mkdir(exist_ok=True)
        if patient_directory.resolve() != patient_directory:
            raise HTTPException(422, "Invalid report storage directory")
        directory = patient_directory / report_id
        directory.mkdir(exist_ok=False)
    except OSError:
        raise HTTPException(503, "Report storage is unavailable") from None
    destination = directory / filename
    sidecar = directory / "extracted.json"
    record = {
        "report_id": report_id, "patient_id": patient_id, "sha256": digest,
        "original_filename": filename, "local_path": str(destination), "page_count": len(pages),
        "byte_size": len(content), "created_at": now(), "updated_at": now(),
        "index_status": "queued", "attempts": 0, "category": category,
        "uploader_id": str(user.get("_id", user.get("username", ""))),
        "uploader_name": user.get("full_name", ""), "uploader_role": user.get("role"),
        "synthetic": patient.get("synthetic", False), "extraction_cached": True,
    }
    try:
        write_durable(destination, content)
        extraction_bytes=json.dumps({"patient_id": patient_id, "document_id": digest,
            "original_filename": filename, "stored_report": filename, "page_count": len(pages),
            "pages": pages}, ensure_ascii=False).encode("utf-8")
        write_durable(sidecar, extraction_bytes)
        record['extraction_sha256']=hashlib.sha256(extraction_bytes).hexdigest()
    except Exception:
        # Only this request's newly created files; never existing documents.
        destination.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        directory.rmdir()
        raise HTTPException(503, "Report storage is unavailable") from None
    try:
        collection.insert_one(record)
    except DuplicateKeyError:
        destination.unlink()
        sidecar.unlink()
        directory.rmdir()
        existing = collection.find_one({"patient_id": patient_id, "sha256": digest})
        if existing is None:
            raise HTTPException(503, "Report storage could not be confirmed") from None
        return {"report": public_report(existing), "message": "This report is already stored."}
    except Exception:
        # An ambiguous database acknowledgement must not delete a possibly committed file.
        raise HTTPException(503, "Report storage could not be confirmed. Retry the same upload.") from None
    return {"report": public_report(record), "message": "Report uploaded. Indexing is queued; viewing and downloading are available now."}


def retry_report(collection, record):
    require_queue_index(collection)
    report_path(record)
    if record.get("index_status") == "failed":
        collection.update_one({"_id": record["_id"], "index_status": "failed"}, {
            "$set": {"index_status": "queued", "updated_at": now()},
            "$unset": {"error_code": "", "index_error": "", "index_output_tail": ""},
        })
    return public_report(collection.find_one({"_id": record["_id"]}))
