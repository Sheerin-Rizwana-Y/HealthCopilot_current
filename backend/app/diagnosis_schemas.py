"""Validated PR16 commands; client-supplied actor/verification metadata is forbidden."""
from datetime import date, datetime, timezone
from typing import Literal
from pydantic import Field, field_validator, model_validator
from .schemas import StrictModel

ClinicalStatus = Literal['active', 'resolved', 'in_remission', 'unknown']
Verification = Literal['pending_review', 'confirmed', 'rejected', 'needs_clarification']

class Reference(StrictModel):
    kind: Literal['symptom_episode', 'measurement', 'report', 'monitoring_configuration', 'legacy_history', 'condition']
    record_id: str = Field(min_length=1, max_length=128)
    version: int | None = Field(default=None, ge=1, strict=True)

class ConditionFields(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default='', max_length=4000)
    reported_onset_date: date | None = None
    medical_history: str = Field(default='', max_length=4000)

    @field_validator('name')
    @classmethod
    def nonblank(cls, value):
        if not value.strip(): raise ValueError('Name must not be blank')
        return value.strip()

    @field_validator('reported_onset_date')
    @classmethod
    def onset(cls, value):
        if value and (value.year < 1900 or value > datetime.now(timezone.utc).date()):
            raise ValueError('Onset must be from 1900 through today UTC')
        return value

class SelfReport(ConditionFields):
    pass

class DiagnosisCreate(ConditionFields):
    clinical_status: ClinicalStatus = 'unknown'
    reason: str = Field(min_length=1, max_length=4000)
    references: list[Reference] = Field(default_factory=list, max_length=20)

    @field_validator('reason')
    @classmethod
    def reason_text(cls, value):
        if not value.strip(): raise ValueError('Reason must not be blank')
        return value.strip()

class Versioned(StrictModel):
    expected_version: int = Field(ge=1, strict=True)

class Review(Versioned):
    action: Literal['confirm', 'reject', 'correct', 'request_clarification']
    reason: str = Field(default='', max_length=4000)
    correction: ConditionFields | None = None
    references: list[Reference] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def consistency(self):
        if self.action != 'confirm' and not self.reason.strip():
            raise ValueError('This action requires a reason')
        if (self.action == 'correct') != (self.correction is not None):
            raise ValueError('Only correction requires complete corrected condition fields')
        return self

class StatusChange(Versioned):
    clinical_status: ClinicalStatus
    reason: str = Field(min_length=1, max_length=4000)

    @field_validator('reason')
    @classmethod
    def nonblank(cls, value):
        if not value.strip(): raise ValueError('Reason must not be blank')
        return value.strip()

class Clarification(Versioned):
    response: str = Field(min_length=1, max_length=4000)

    @field_validator('response')
    @classmethod
    def nonblank(cls, value):
        if not value.strip(): raise ValueError('Response must not be blank')
        return value.strip()

class NoteCreate(StrictModel):
    category: Literal['observation', 'diagnosis_review', 'follow_up', 'treatment_recommendation']
    text: str = Field(min_length=1, max_length=8000)
    visibility: Literal['author_only', 'patient', 'care_team'] = 'author_only'
    references: list[Reference] = Field(default_factory=list, max_length=20)

    @field_validator('text')
    @classmethod
    def nonblank(cls, value):
        if not value.strip(): raise ValueError('Note must not be blank')
        return value.strip()

class NoteAmend(NoteCreate, Versioned):
    reason: str = Field(min_length=1, max_length=4000)

    @field_validator('reason')
    @classmethod
    def nonblank_reason(cls, value):
        if not value.strip(): raise ValueError('Reason must not be blank')
        return value.strip()
