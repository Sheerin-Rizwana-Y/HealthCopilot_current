"""Central role policy. Future capabilities are documented, not executable grants."""
ROLES = frozenset({"patient", "caregiver", "family_member", "doctor", "admin", "technician"})
CARE = frozenset({"patient", "caregiver", "family_member", "doctor"})
PERMISSIONS = {
    "personal_medications.write": frozenset({"patient", "family_member"}),
    "prescriptions.write": frozenset({"doctor"}),
    'conditions.report': frozenset({'patient'}),
    'diagnoses.write': frozenset({'doctor'}),
    "measurements.write": frozenset({"caregiver"}),
    "monitoring.write": frozenset({"doctor"}),
    "episodes.write": frozenset({"caregiver"}),
    "self": ROLES, "patients.list": ROLES, "medical.read": CARE,
    "reports.read": CARE, "reports.write": CARE,
    "vitals.write": frozenset({"caregiver", "doctor"}),
    "symptoms.write": frozenset({"patient", "caregiver", "doctor"}),
    "history.write": frozenset({"patient", "caregiver", "doctor"}),
    "medications.write": frozenset({"patient", "family_member", "doctor"}),
    "adherence.write": frozenset({"caregiver"}),
    "contacts.write": frozenset({"patient"}),
    "emergency.respond": CARE,
    "emergency.acknowledge": frozenset({"caregiver", "family_member", "doctor"}),
    "emergency.resolve": frozenset({"caregiver"}),
    "alerts.acknowledge": frozenset({"caregiver", "doctor"}),
    "admin": frozenset({"admin"}), "system": frozenset({"admin", "technician"}),
}
PUBLIC_ENDPOINTS = frozenset({"health_check", "login", "register_patient", "accept_invitation",
    "ingest_device_reading", "device_alert_state"})  # Device routes retain their separate token gate.
ENDPOINT_PERMISSIONS = {
    "create_personal_medication": "personal_medications.write",
    "create_prescription": "prescriptions.write",
    **dict.fromkeys(["update_medication_record", "change_medication_lifecycle"], "medications.write"),
    **dict.fromkeys(["record_medication_adherence", "correct_medication_adherence"], "adherence.write"),
    **dict.fromkeys(["list_medication_records", "read_medication_record", "medication_version_history", "medication_occurrences", "medication_adherence_history", "medication_adherence_corrections", "medication_summary", "medication_eligibility"], "medical.read"),
    **dict.fromkeys(['submit_medical_condition', 'respond_condition_clarification'], 'conditions.report'),
    **dict.fromkeys(['create_diagnosis', 'review_medical_condition', 'change_condition_status', 'create_clinical_note', 'amend_clinical_note'], 'diagnoses.write'),
    **dict.fromkeys(['list_medical_conditions', 'read_medical_condition', 'medical_condition_history', 'list_clinical_notes', 'read_clinical_note', 'clinical_note_history'], 'medical.read'),
    "record_periodic_measurement": "measurements.write",
    **dict.fromkeys(["list_periodic_measurements", "latest_periodic_measurement", "periodic_measurement_trends", "read_periodic_measurement", "periodic_monitoring_schedule"], "medical.read"),
    **dict.fromkeys(["create_monitoring_configuration", "update_monitoring_configuration", "activate_monitoring_configuration", "deactivate_monitoring_configuration"], "monitoring.write"),
    **dict.fromkeys(["list_monitoring_configurations", "read_monitoring_configuration", "monitoring_configuration_history"], "medical.read"),
    "list_pain_summaries": "medical.read",
    "read_pain_summary": "medical.read",
    **dict.fromkeys(["create_symptom_episode", "add_symptom_observation", "resolve_symptom_episode"], "episodes.write"),
    **dict.fromkeys(["list_symptom_episodes", "read_symptom_episode", "list_symptom_observations"], "medical.read"),
    **dict.fromkeys(["who_am_i", "change_own_password", "get_profile", "update_profile", "get_profile_links"], "self"),
    **dict.fromkeys(["admin_list_users", "admin_list_invitations", "admin_list_patient_contact_requests",
        "admin_assign_existing_contact", "admin_invite_user", "admin_rotate_invitation_link",
        "admin_update_user", "create_patient", "admin_audit"], "admin"),
    **dict.fromkeys(["get_patient", "dashboard_summary", "list_vitals", "get_emergency_status",
        "list_emergency_events", "get_emergency_contacts", "list_symptoms", "list_history",
        "list_alerts", "list_medications", "list_medication_events", "explain_patient_context"], "medical.read"),
    **dict.fromkeys(["list_reports", "report_status", "download_report", "view_report"], "reports.read"),
    **dict.fromkeys(["upload_report", "retry_report_processing"], "reports.write"),
    "list_patients": "patients.list", "create_vital": "vitals.write",
    "create_symptom": "symptoms.write", "create_history": "history.write",
    "create_medication": "medications.write", "log_medication_event": "adherence.write",
    "update_emergency_contacts": "contacts.write", "person_responds_to_emergency": "emergency.respond",
    "caregiver_acknowledges_emergency": "emergency.acknowledge", "resolve_emergency": "emergency.resolve",
    "acknowledge_alert": "alerts.acknowledge", "system_status": "system",
}


def can(role, permission):
    return role in PERMISSIONS.get(permission, ())
