from __future__ import annotations

import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.schemas import (
    AdminInviteRequest,
    ChangePasswordRequest,
    PatientRegisterRequest,
)


class PatientRegistrationSchemaTests(unittest.TestCase):
    def test_email_is_normalized_and_patient_role_is_not_user_selectable(self):
        payload = PatientRegisterRequest(
            full_name="  Test Patient  ",
            email=" TEST.PATIENT@EXAMPLE.COM ",
            password="strongpass123",
            phone="+919876543210",
            linked_contacts=[{
                "role": "caregiver",
                "full_name": "Test Caregiver",
                "email": "CARE.GIVER@example.com",
                "phone": "+919876543211",
            }],
        )
        self.assertEqual(payload.email, "test.patient@example.com")
        self.assertEqual(payload.full_name, "Test Patient")
        self.assertEqual(payload.linked_contacts[0].email, "care.giver@example.com")

    def test_phone_required_and_normalized(self):
        base = dict(full_name="Test Patient", email="patient@example.com", password="strongpass123")
        for phone in (None, "", "123", "9876543210"):
            with self.assertRaises(ValueError):
                PatientRegisterRequest(**base, phone=phone)
        self.assertEqual(PatientRegisterRequest(**base, phone="+91 98765-43210").phone, "+919876543210")

    def test_contact_phone_required(self):
        with self.assertRaises(ValueError):
            PatientRegisterRequest(full_name="Test Patient", email="patient@example.com", password="strongpass123", phone="+919876543210", linked_contacts=[dict(role="doctor", full_name="Test Doctor", email="doctor@example.com")])

    def test_public_registration_cannot_select_an_admin_role(self):
        with self.assertRaises(Exception):
            PatientRegisterRequest(
                full_name="Test Patient",
                email="patient@example.com",
                password="strongpass123",
                phone="+919876543210",
                role="admin",
            )

    def test_duplicate_contact_emails_are_rejected(self):
        with self.assertRaises(Exception):
            PatientRegisterRequest(
                full_name="Test Patient",
                email="patient@example.com",
                password="strongpass123",
                phone="+919876543210",
                linked_contacts=[
                    {"role": "caregiver", "full_name": "Caregiver", "email": "same@example.com", "phone": "+919876543211"},
                    {"role": "doctor", "full_name": "Doctor", "email": "same@example.com", "phone": "+919876543211"},
                ],
            )

    def test_duplicate_contact_roles_are_rejected(self):
        with self.assertRaises(Exception):
            PatientRegisterRequest(
                full_name="Test Patient",
                email="patient@example.com",
                password="strongpass123",
                phone="+919876543210",
                linked_contacts=[
                    {"role": "caregiver", "full_name": "Care One", "email": "one@example.com", "phone": "+919876543211"},
                    {"role": "caregiver", "full_name": "Care Two", "email": "two@example.com", "phone": "+919876543211"},
                ],
            )

    def test_patient_password_requires_letter_and_number(self):
        with self.assertRaises(Exception):
            PatientRegisterRequest(
                full_name="Test Patient",
                email="patient@example.com",
                password="onlylettersxxx",
            phone="+919876543210",
            )

    def test_admin_can_invite_technician_but_technician_has_no_initial_patient_access(self):
        payload = AdminInviteRequest(
            full_name="Device Technician",
            email="tech@example.com",
            role="technician",
        )
        self.assertEqual(payload.role, "technician")
        with self.assertRaises(Exception):
            AdminInviteRequest(
                full_name="Device Technician",
                email="tech@example.com",
                role="technician",
                patient_ids=["PAT-123"],
            )

    def test_password_change_requires_different_password(self):
        with self.assertRaises(Exception):
            ChangePasswordRequest(
                current_password="strongpass123",
                new_password="strongpass123",
                confirm_password="strongpass123",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
