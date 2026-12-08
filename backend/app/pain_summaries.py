"""Calculated summaries of explicitly reported pain; no inferred daily readings."""
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from . import symptom_episodes as episodes
from .dependencies import get_current_user
from .serialization import serialize_document
from .symptom_schemas import parse_time

router = APIRouter(prefix="/api/v1/patients/{patient_id}/pain-summaries", tags=["Pain summaries"])


def date_window(days=None, start=None, end=None):
    if days is not None and days not in (7, 30, 90):
        raise HTTPException(422, 'Days must be 7, 30 or 90')
    if days is not None and (start is not None or end is not None):
        raise HTTPException(422, "Use days or custom start/end, not both")
    try:
        lower = parse_time(start) if start else None
        upper = parse_time(end) if end else None
        # Date-only end includes the whole UTC calendar day.
        if end and len(end) == 10:
            upper += timedelta(days=1)
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(422, "Use ISO dates or timezone-aware date-times") from None
    if days is not None:
        upper = episodes.utcnow()
        lower = upper - timedelta(days=days)
    if lower and upper and lower >= upper:
        raise HTTPException(422, "Start must precede end")
    return lower, upper


def pain_query(patient_id):
    # Explicit category, not a medical diagnosis or keyword inference.
    return {"patient_id": patient_id, "category": "pain",
        "occurrence_pattern": {"$in": ["prolonged", "recurring"]}}


def summarize(row, lower, upper):
    selected = [e for e in row["observations"]
        if (lower is None or e["recorded_at"] >= lower)
        and (upper is None or e["recorded_at"] < upper)]
    points = []
    ambiguous = 0
    for event in selected:
        if "reported_fields" in event:
            reported = "pain_score" in event["reported_fields"]
        else:
            # PR12 creation is an actual initial score; later snapshots cannot
            # reliably distinguish explicit repetition from carried-forward state.
            reported = event["kind"] == "created"
            if not reported and event.get("pain_score") is not None:
                ambiguous += 1
        if reported and event.get("pain_score") is not None:
            points.append({"observation_id": event["observation_id"], "version": event["version"],
                "recorded_at": event["recorded_at"], "pain_score": event["pain_score"]})
    values = [p["pain_score"] for p in points]
    return serialize_document({"episode": episodes.episode_view(row),
        "summary_kind": "calculated_from_reported_observations",
        "window": {"start_inclusive": lower, "end_exclusive": upper},
        "observation_count": len(selected), "total_observation_count": len(row["observations"]),
        "score_count": len(values), "first_score": values[0] if values else None,
        "latest_score": values[-1] if values else None,
        "latest_score_at": points[-1]["recorded_at"] if points else None,
        "last_observation_at": selected[-1]["recorded_at"] if selected else None,
        "minimum_score": min(values) if values else None, "maximum_score": max(values) if values else None,
        "average_score": sum(values)/len(values) if values else None,
        "legacy_ambiguous_score_count": ambiguous, "score_history": points})


@router.get("")
def list_pain_summaries(patient_id: str,
    status: Literal["ongoing", "resolved", "all"] = "ongoing",
    days: int | None = None,
    start: str | None = None, end: str | None = None,
    offset: int = Query(default=0, ge=0, le=100000),
    limit: int = Query(default=10, ge=1, le=20), user=Depends(get_current_user)):
    episodes.scope(patient_id, user)
    lower, upper = date_window(days, start, end)
    query = pain_query(patient_id)
    if status == "ongoing":
        query["status"] = {"$in": ["active", "improving", "worsening"]}
    elif status == "resolved":
        query["status"] = "resolved"
    rows = episodes.db.symptom_episodes.find(query).sort([("updated_at", -1), ("episode_id", 1)]).skip(offset).limit(limit)
    return [summarize(row, lower, upper) for row in rows]


@router.get("/{episode_id}")
def read_pain_summary(patient_id: str, episode_id: str, days: int | None = None,
    start: str | None = None, end: str | None = None, user=Depends(get_current_user)):
    episodes.scope(patient_id, user)
    lower, upper = date_window(days, start, end)
    row = episodes.db.symptom_episodes.find_one({**pain_query(patient_id), "episode_id": episode_id})
    if not row:
        raise HTTPException(404, "Episode not found")
    return summarize(row, lower, upper)
