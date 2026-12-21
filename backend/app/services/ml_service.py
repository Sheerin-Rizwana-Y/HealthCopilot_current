from __future__ import annotations

from ..config import PROJECT_ROOT


def model_status() -> dict:
    """Do not guess feature schemas or activate unvalidated experimental models."""
    from .research_models import diagnostics
    model_dir = PROJECT_ROOT / "models"
    artifacts = sorted(str(p.relative_to(PROJECT_ROOT)) for p in model_dir.glob("**/*") if p.is_file()) if model_dir.exists() else []
    return {
        "research_components": diagnostics(),
        "fall_detection": {
            "status": "research_only",
            "reason": "Fixed-contract research adapter is available but disabled by default; never drives emergency alerts.",
        },
        "vitals_model": {
            "status": "disabled",
            "reason": "The current experimental model metrics are not sufficient for clinical alerting; not used to drive alerts.",
        },
        "discovered_model_files": artifacts,
        "note": "RAG/LLM explanations do not override independent rule alerts. Model integration is intentionally fail-closed until the exact artifacts and input schemas are confirmed.",
    }
