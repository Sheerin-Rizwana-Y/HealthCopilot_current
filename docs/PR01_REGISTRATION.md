# PR 01 — Registration validation

Baseline: f27df273e42df5bcf2e11d41e7d0925d1a3d5a2a (uploaded GitHub ZIP).
Extract into project root, replacing only listed files. Merge existing local .gitignore rules if customized. Never replace .env. No database migration required for this patch.

Patient and any supplied linked contact now require a phone with explicit country code; blank contact sections remain optional. Relationship input removed, API field retained for compatibility. Admin invitations and profile fields remain future work. Existing encrypted records and accounts are unchanged.

Check root .env for EMERGENCY_CONTACT_ENCRYPTION_KEY. If missing, recover the original key if encrypted records exist. Only for a fresh installation without encrypted records generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Save privately and restart backend. Never use a published example key. If published credentials were used, rotate passwords and plan encryption key migration before changing the key. Ignore rules do not remove tracked files or history; inspect `git ls-files rag-llm/embeddings/patients rag-llm/knowledge_base/patients` and keep repository private if sensitive data exists.

Tests executed: 9 backend registration schema tests passed; 5 Node validation tests passed. Full backend suite blocked at collection by missing pymongo. Live MongoDB, SMTP, frontend build and browser tests not verified. Run from backend `python -m pytest tests/test_account_registration_schemas.py -v`; from frontend `node --test tests/registrationValidation.test.js` and `npm run build`. Test valid registration with controlled email addresses, invalid contact email, missing phone, duplicate email, and successful invitation acceptance. Expect HTTP 201 for valid registration with configured encryption and database.

Branch: fix/registration. Commit: Fix registration validation and protect configuration templates. Open PR into main after testing. Stage only patch files. Progress: PR01 prepared, not merged; 0/20 confirmed merged PRs. Next PR: medical report processing.
