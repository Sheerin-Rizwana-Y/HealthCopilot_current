"""Structured observations, never confirmed diagnoses."""
from datetime import date, datetime, timezone
from typing import Literal
from pydantic import Field, field_validator, model_validator
from .schemas import StrictModel

Severity = Literal["mild", "moderate", "severe"]
EpisodeStatus = Literal["active", "improving", "worsening", "resolved"]

def utcnow():
    return datetime.now(timezone.utc)

def parse_time(value):
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), datetime.min.time(), timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Date-times require a timezone offset")
    return parsed.astimezone(timezone.utc)

class PainDetails(StrictModel):
    pain_characteristics: str | None = Field(default=None, max_length=500)
    pain_triggers: str | None = Field(default=None, max_length=1000)
    relieving_factors: str | None = Field(default=None, max_length=1000)
    mobility_impact: str | None = Field(default=None, max_length=500)
    sleep_impact: str | None = Field(default=None, max_length=500)
    daily_activity_impact: str | None = Field(default=None, max_length=1000)
    pain_pattern: Literal["continuous", "intermittent"] | None = None

class Measurements(PainDetails):
    pain_score: int | None = Field(default=None, ge=0, le=10, strict=True)
    temperature: float | None = Field(default=None, allow_inf_nan=False, strict=True)
    temperature_unit: Literal["C", "F"] | None = None

    @model_validator(mode="after")
    def temperature_pair(self):
        if (self.temperature is None) != (self.temperature_unit is None):
            raise ValueError("Temperature and unit must be supplied together")
        if self.temperature is not None:
            minimum = -273.15 if self.temperature_unit == "C" else -459.67
            if not minimum <= self.temperature <= 1000000:
                raise ValueError("Temperature must be finite and above absolute zero")
        return self

class EpisodeCreate(Measurements):
    name: str = Field(min_length=1, max_length=100)
    category: str = Field(default="other", min_length=1, max_length=80)
    body_location: str = Field(default="", max_length=100)
    side: Literal["left", "right", "both", "not_applicable"] = "not_applicable"
    onset_at: str = Field(min_length=10, max_length=40)
    severity: Severity
    description: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)
    occurrence_pattern: Literal["temporary", "recurring", "prolonged"] = "temporary"
    previous_episode_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

    @field_validator("name", "category")
    @classmethod
    def nonblank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Must not be blank")
        return value

    @field_validator("onset_at")
    @classmethod
    def valid_onset(cls, value):
        try:
            parsed = parse_time(value)
        except (ValueError, TypeError):
            raise ValueError("Use YYYY-MM-DD or an ISO date-time with timezone") from None
        if parsed > utcnow() or parsed.year < 1900:
            raise ValueError("Onset must be from 1900 through the present")
        return value

class ObservationCreate(Measurements):
    expected_version: int = Field(ge=1, strict=True)
    status: Literal["active", "improving", "worsening"] | None = None
    severity: Severity | None = None
    notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def meaningful_input(self):
        if not self.notes.strip() and not (self.model_fields_set - {"expected_version", "notes"}):
            raise ValueError("Provide a changed observation or notes")
        if ("status" in self.model_fields_set and self.status is None) or ("severity" in self.model_fields_set and self.severity is None):
            raise ValueError("Status and severity cannot be null")
        return self

class EpisodeResolve(StrictModel):
    expected_version: int = Field(ge=1, strict=True)
    notes: str = Field(min_length=1, max_length=2000)
    resolved_at: datetime | None = None

    @field_validator("notes")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Resolution notes are required")
        return value.strip()

    @field_validator("resolved_at")
    @classmethod
    def valid_resolution(cls, value):
        if value is not None and (value.tzinfo is None or value > utcnow()):
            raise ValueError("Resolution must be a timezone-aware date-time no later than now")
        return value
