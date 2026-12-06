from __future__ import annotations

from datetime import date, datetime, timezone
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(StrictModel):
    username: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class PatientCreate(StrictModel):
    patient_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    display_name: str = Field(min_length=1, max_length=120)
    synthetic: bool = False


class VitalCreate(StrictModel):
    heart_rate_bpm: int | None = Field(default=None, ge=20, le=250)
    spo2_percent: float | None = Field(default=None, ge=50, le=100)
    temperature_c: float | None = Field(default=None, ge=25, le=45)
    fall_detected: bool = False
    medicine_box_open: bool | None = None
    motion_event: str | None = Field(default=None, max_length=80)
    movement_detected: bool | None = None
    movement_level: float | None = Field(default=None, ge=0, le=10)
    signal_quality: Literal["good", "poor", "unknown"] = "unknown"
    source: Literal["caregiver_manual", "esp32", "simulator"] = "caregiver_manual"
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def require_measurement_or_event(self):
        if all(v is None for v in (self.heart_rate_bpm, self.spo2_percent, self.temperature_c)) and not self.fall_detected and self.medicine_box_open is None and not self.motion_event and self.movement_detected is None and self.movement_level is None:
            raise ValueError("Provide at least one measurement or device event")
        return self


class SymptomCreate(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    severity: Literal["mild", "moderate", "severe"]
    onset_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    notes: str = Field(default="", max_length=500)


class HistoryCreate(StrictModel):
    category: Literal["condition", "diagnosis", "medication", "allergy", "other"]
    name: str = Field(min_length=1, max_length=120)
    details: str = Field(default="", max_length=500)
    reported_on: date = Field(default_factory=date.today)


class MedicationCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    dosage_text: str = Field(default="Not recorded", max_length=120)
    schedule_text: str = Field(default="Not recorded", max_length=200)
    notes: str = Field(default="", max_length=400)


class MedicationEventCreate(StrictModel):
    event: Literal["box_opened", "dose_marked_taken", "dose_missed", "refill"]
    notes: str = Field(default="", max_length=300)
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExplainRequest(StrictModel):
    question: str = Field(min_length=4, max_length=500)
    top_k: int = Field(default=3, ge=1, le=8)


class DeviceIngestRequest(StrictModel):
    patient_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    person_response: bool = False
    device_id: str = Field(min_length=1, max_length=80)
    heart_rate_bpm: int | None = Field(default=None, ge=20, le=250)
    spo2_percent: float | None = Field(default=None, ge=50, le=100)
    temperature_c: float | None = Field(default=None, ge=25, le=45)
    fall_detected: bool = False
    medicine_box_open: bool | None = None
    motion_event: str | None = Field(default=None, max_length=80)
    movement_detected: bool | None = None
    movement_level: float | None = Field(default=None, ge=0, le=10)
    signal_quality: Literal["good", "poor", "unknown"] = "unknown"
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def require_measurement_or_event(self):
        if all(v is None for v in (self.heart_rate_bpm, self.spo2_percent, self.temperature_c)) and not self.fall_detected and self.medicine_box_open is None and not self.motion_event and self.movement_detected is None and self.movement_level is None and not self.person_response:
            raise ValueError("Provide at least one measurement, device event, or person response")
        return self


class EmergencyContactInput(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    relationship: str = Field(default="caregiver", max_length=50)
    phone: str = Field(min_length=9, max_length=16, pattern=r"^\+[1-9][0-9]{7,14}$")
    priority: int = Field(default=1, ge=1, le=3)


class EmergencyContactsUpdate(StrictModel):
    contacts: list[EmergencyContactInput] = Field(max_length=3)

    @model_validator(mode="after")
    def unique_priorities(self):
        priorities = [item.priority for item in self.contacts]
        if len(priorities) != len(set(priorities)):
            raise ValueError("Each emergency contact must have a unique priority")
        if priorities and 1 not in priorities:
            raise ValueError("The primary emergency contact must have priority 1")
        return self


class PersonResponseRequest(StrictModel):
    person_is_responsive: bool = True


class EmergencyResolveRequest(StrictModel):
    safety_confirmed: bool
    notes: str = Field(min_length=3, max_length=300)


# Account management schemas. Public registration is restricted to patients;
# other roles are created through patient-linked or Admin-issued invitations.
AccountRole = Literal["patient", "caregiver", "family_member", "doctor", "technician", "admin"]


def _normalize_email(value: str) -> str:
    normalized = value.strip().lower()
    if len(normalized) > 254 or not __import__("re").fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
        raise ValueError("Enter a valid email address")
    return normalized


def _normalize_registration_phone(value: str) -> str:
    # Require an explicit country code; do not guess the patient's country.
    normalized = re.sub(r"[ ()-]", "", value.strip())
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", normalized):
        raise ValueError("Enter a phone number with country code, e.g. +919876543210")
    return normalized


def _validate_new_password(value: str) -> str:
    if len(value) < 10:
        raise ValueError("Password must contain at least 10 characters")
    if not any(char.isalpha() for char in value) or not any(char.isdigit() for char in value):
        raise ValueError("Password must contain at least one letter and one number")
    return value


class LinkedContactInput(StrictModel):
    role: Literal["caregiver", "family_member", "doctor"]
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=6, max_length=254)
    phone: str = Field(min_length=1, max_length=24)
    relationship: str = Field(default="", max_length=80)

    @model_validator(mode="after")
    def normalize_contact(self):
        self.email = _normalize_email(self.email)
        if len(self.full_name.strip()) < 2:
            raise ValueError("Enter the contact's full name")
        self.phone = _normalize_registration_phone(self.phone)
        self.full_name = self.full_name.strip()
        self.relationship = self.relationship.strip()
        return self


class PatientRegisterRequest(StrictModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=6, max_length=254)
    password: str = Field(min_length=10, max_length=128)
    phone: str = Field(min_length=1, max_length=24)
    linked_contacts: list[LinkedContactInput] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def validate_registration(self):
        self.full_name = self.full_name.strip()
        if len(self.full_name) < 2:
            raise ValueError("Enter the patient's full name")
        self.email = _normalize_email(self.email)
        self.password = _validate_new_password(self.password)
        self.phone = _normalize_registration_phone(self.phone)
        roles = [contact.role for contact in self.linked_contacts]
        if len(roles) != len(set(roles)):
            raise ValueError("Add at most one contact for each role")
        contact_emails = [contact.email for contact in self.linked_contacts]
        if len(contact_emails) != len(set(contact_emails)):
            raise ValueError("Each linked contact must use a different email address")
        if any(contact.email == self.email for contact in self.linked_contacts):
            raise ValueError("A linked contact must use a different email from the patient")
        return self


class InvitationAcceptRequest(StrictModel):
    phone: str = Field(min_length=1, max_length=24)
    token: str = Field(min_length=32, max_length=256)
    password: str = Field(min_length=10, max_length=128)

    @model_validator(mode="after")
    def validate_password(self):
        self.password = _validate_new_password(self.password)
        self.phone = _normalize_registration_phone(self.phone)
        return self


class ChangePasswordRequest(StrictModel):
    confirm_password: str = Field(min_length=10, max_length=128)
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)

    @model_validator(mode="after")
    def validate_password(self):
        if self.new_password != self.confirm_password:
            raise ValueError("The new passwords do not match")
        self.new_password = _validate_new_password(self.new_password)
        if self.current_password == self.new_password:
            raise ValueError("New password must be different from the current password")
        return self


class AdminInviteRequest(StrictModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=6, max_length=254)
    role: Literal["caregiver", "family_member", "doctor", "technician", "admin"]
    patient_ids: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def normalize_invite(self):
        self.full_name = self.full_name.strip()
        if len(self.full_name) < 2:
            raise ValueError("Enter the user's full name")
        self.email = _normalize_email(self.email)
        self.patient_ids = list(dict.fromkeys(item.strip() for item in self.patient_ids if item.strip()))
        if self.role in {"technician", "admin"} and self.patient_ids:
            raise ValueError("Administrative and technical invitations cannot include patient medical access")
        return self


class AdminUserUpdateRequest(StrictModel):
    role: AccountRole | None = None
    is_active: bool | None = None
    patient_ids: list[str] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def normalize_update(self):
        if self.patient_ids is not None:
            self.patient_ids = list(dict.fromkeys(item.strip() for item in self.patient_ids if item.strip()))
        return self


class ProfileUpdateRequest(StrictModel):
    # A full editable profile form: phone cannot be omitted, even for legacy accounts.
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=1, max_length=24)
    date_of_birth: date | None = None
    gender: Literal["", "female", "male", "other", "prefer_not_to_say"] = ""
    address: str = Field(default="", max_length=500)
    hospital_clinic: str = Field(default="", max_length=200)

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Enter your full name")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value):
        return _normalize_registration_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def validate_birth(cls, value):
        if value and (value > date.today() or value.year < 1900):
            raise ValueError("Date of birth must be between 1900-01-01 and today")
        return value

    @field_validator("address", "hospital_clinic")
    @classmethod
    def strip_text(cls, value):
        return value.strip()
