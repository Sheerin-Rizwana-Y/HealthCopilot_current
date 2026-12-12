"""Structured medication commands. No clinical dose limits or recommendations."""
from datetime import date, datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import Field, StrictInt, field_validator, model_validator
from .schemas import StrictModel

class Schedule(StrictModel):
    kind: Literal['daily', 'weekdays', 'weekly', 'interval', 'as_needed']
    timezone: str = Field(min_length=1, max_length=80)
    times: list[str] = Field(default_factory=list, max_length=24)
    weekdays: list[StrictInt] = Field(default_factory=list, max_length=7)
    interval_days: int | None = Field(default=None, ge=1, le=366, strict=True)

    @model_validator(mode='after')
    def validate_schedule(self):
        import re
        try: ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError): raise ValueError('Timezone must be an installed IANA timezone')
        if any(not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', t) for t in self.times):
            raise ValueError('Times must be local HH:MM')
        if len(set(self.times)) != len(self.times): raise ValueError('Duplicate times')
        if any(type(d) is not int or not 0 <= d <= 6 for d in self.weekdays) or len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError('Weekdays must be unique integers 0 (Monday) through 6')
        if self.kind == 'as_needed':
            if self.times or self.weekdays or self.interval_days is not None: raise ValueError('As-needed has no scheduled obligations')
        elif not self.times: raise ValueError('Scheduled medications require explicit times')
        if self.kind in {'weekly', 'weekdays'}:
            if not self.weekdays or (self.kind == 'weekly' and len(self.weekdays) != 1): raise ValueError('Select weekdays')
        elif self.weekdays: raise ValueError('Weekdays only apply to weekly/weekday schedules')
        if (self.kind == 'interval') != (self.interval_days is not None): raise ValueError('Interval schedules require interval_days only')
        self.times.sort()
        self.weekdays.sort()
        return self

class MedicationFields(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    generic_name: str | None = Field(default=None, max_length=200)
    form: str = Field(min_length=1, max_length=80)
    strength: float | None = Field(default=None, gt=0, allow_inf_nan=False, strict=True)
    strength_unit: str | None = Field(default=None, min_length=1, max_length=80)
    dose: float = Field(gt=0, allow_inf_nan=False, strict=True)
    dose_unit: str = Field(min_length=1, max_length=80)
    route: str = Field(min_length=1, max_length=80)
    schedule: Schedule
    start_date: date
    end_date: date | None = None
    purpose: str = Field(default='', max_length=2000)
    instructions: str = Field(default='', max_length=4000)
    condition_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator('name', 'form', 'dose_unit', 'route', 'strength_unit')
    @classmethod
    def nonblank(cls, value):
        if value is not None and not value.strip(): raise ValueError('Field must not be blank')
        return value.strip() if value is not None else None

    @model_validator(mode='after')
    def dates_and_strength(self):
        if self.start_date.year < 1900 or self.start_date.year > 9998: raise ValueError('Start date out of supported range')
        if self.end_date and (self.end_date < self.start_date or self.end_date.year > 9998): raise ValueError('End date must follow start date')
        if (self.strength is None) != (self.strength_unit is None): raise ValueError('Strength and unit must be provided together')
        return self

class PrescriptionCreate(MedicationFields):
    prescription_source: str = Field(min_length=1, max_length=1000)
    @field_validator('prescription_source')
    @classmethod
    def source_nonblank(cls, value):
        if not value.strip(): raise ValueError('Prescription source required')
        return value.strip()

class Change(StrictModel):
    expected_version: int = Field(ge=1, strict=True)
    reason: str = Field(min_length=1, max_length=2000)
    @field_validator('reason')
    @classmethod
    def reason_nonblank(cls, value):
        if not value.strip(): raise ValueError('Reason required')
        return value.strip()

class MedicationUpdate(Change):
    medication: MedicationFields

class Lifecycle(Change):
    status: Literal['discontinued', 'completed']

class AdherenceReport(StrictModel):
    medication_version: int = Field(ge=1, strict=True)
    occurrence_id: str = Field(min_length=64, max_length=64, pattern=r'^[a-f0-9]+$')
    scheduled_at: datetime | None = None
    actual_at: datetime | None = None
    status: Literal['taken', 'missed', 'skipped', 'refused']
    reason: str = Field(default='', max_length=2000)
    notes: str = Field(default='', max_length=2000)
    expected_version: int = Field(default=0, ge=0, le=0, strict=True)

    @field_validator('scheduled_at', 'actual_at')
    @classmethod
    def aware(cls, value):
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None: raise ValueError('Timestamp requires explicit timezone offset')
            if value.microsecond % 1000: raise ValueError('Use millisecond timestamp precision')
            return value.astimezone(timezone.utc)
        return value

    @model_validator(mode='after')
    def outcome(self):
        if (self.status == 'taken') != (self.actual_at is not None): raise ValueError('Only Taken requires actual_at')
        if self.status == 'skipped' and not self.reason.strip(): raise ValueError('Skipped requires reason')
        return self

class AdherenceCorrection(StrictModel):
    expected_version: int = Field(ge=1, strict=True)
    status: Literal['taken', 'missed', 'skipped', 'refused']
    actual_at: datetime | None = None
    reason: str = Field(min_length=1, max_length=2000)
    notes: str = Field(default='', max_length=2000)
    _aware = field_validator('actual_at')(AdherenceReport.aware.__func__)
    _reason = field_validator('reason')(Change.reason_nonblank.__func__)
    @model_validator(mode='after')
    def outcome(self):
        if (self.status == 'taken') != (self.actual_at is not None): raise ValueError('Only Taken requires actual_at')
        return self
