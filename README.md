# LIFORA — Smart Elderly Care Monitoring System

**Personalized health monitoring · Caregiver collaboration · Intelligent alerting**

LIFORA is a research-oriented smart elderly care platform designed to help elderly individuals, caregivers, family members and healthcare professionals coordinate ongoing health monitoring. It combines physiological sensor monitoring, patient-specific health requirements, longitudinal symptom tracking, medical report management and an evolving AI-assisted decision-support framework.

> **Development status:** Active development. This repository is a research prototype, not a clinically validated medical device or a substitute for professional medical care.

## Table of contents

- [Project overview](#project-overview)
- [Research objectives](#research-objectives)
- [System architecture](#system-architecture)
- [User roles](#user-roles)
- [Core modules](#core-modules)
- [AI and research framework](#ai-and-research-framework)
- [Hardware](#hardware)
- [Technology stack](#technology-stack)
- [Getting started](#getting-started)
- [Security and privacy](#security-and-privacy)
- [Testing](#testing)
- [Development roadmap](#development-roadmap)
- [Contribution workflow](#contribution-workflow)
- [Limitations](#limitations)

## Project overview

Elderly care often involves fragmented medical records, occasional phone calls, irregular measurements and limited visibility into changes in a patient's condition. Conventional threshold-based monitoring can also lack the context needed to distinguish persistent health changes from isolated readings.

LIFORA aims to provide a shared, patient-centered platform that allows authorized users to monitor health changes over time without requiring unnecessary daily reporting. For example, a caregiver can record an episode of knee pain once, update it when the condition changes and mark it resolved when appropriate. A family member can review its progression remotely. A doctor can configure different monitoring requirements for patients with hypertension, diabetes or thyroid conditions.

The platform separates continuous physiological monitoring, periodic measurements and event-based observations, rather than treating every health condition as a continuous sensor stream.

## Research objectives

The project investigates enhancements to conventional threshold-based alerts through a hybrid AI-assisted monitoring framework incorporating Retrieval-Augmented Generation (RAG), convolutional neural networks (CNN) and Random Forest methods. The research compares the proposed approach with baseline alerting systems. The IEEE manuscript has been completed according to the project team's progress report; manuscript completion does not imply clinical validation or publication acceptance.

Objectives:

- Support individualized monitoring instead of identical requirements for every patient.
- Preserve longitudinal health observations and relevant medical context.
- Investigate contextual decision support and alert quality against baseline threshold-based methods.
- Maintain deterministic emergency rules independently of AI availability.
- Enable secure collaboration among patients, caregivers, family members and doctors.
- Evaluate the integrated system using reproducible tests and documented research metrics.

## System architecture

The following diagram represents the intended integrated architecture. Dashed connections indicate planned or incomplete integration.

```mermaid
flowchart TD
    U[Patient / Caregiver / Family / Doctor] --> F[React web application]
    A[Admin / Technician] --> F
    F --> API[FastAPI REST API]
    API --> RBAC[Authentication and patient-scoped authorization]
    RBAC --> H[Health monitoring and clinical workflows]
    H --> DB[(MongoDB)]
    RBAC --> R[Medical report management]
    R --> DB
    R --> W[Report indexing worker]
    W --> V[(FAISS vector index)]
    V --> G[RAG and Groq language model]
    ESP[ESP32 and health sensors] -.-> S[Sensor ingestion]
    S --> DB
    S --> T[Deterministic threshold alerts]
    S -.-> M[CNN / Random Forest research models]
    M -.-> C[Contextual decision support]
    G -.-> C
    C -.-> H
    T -.-> N[Unified alert and notification workflow]
```

The frontend communicates with the backend through authenticated APIs. MongoDB stores structured health and account data, while FAISS supports retrieval of indexed report content. The intended AI layer supplements rather than replaces deterministic safety rules. Hardware integration and end-to-end model inference remain pending.

## User roles

| Role | Intended responsibilities |
| --- | --- |
| Patient | View personal health information, reports, monitoring history and permitted personal medication records. |
| Caregiver | Record symptoms, pain changes, periodic measurements and medication adherence for assigned patients. |
| Family member | Review linked patient health trends, reports, monitoring status and permitted medication information remotely. |
| Doctor | Review assigned patient records, configure monitoring requirements, review diagnoses and manage clinical prescriptions. |
| Admin | Manage authorized accounts and technician provisioning; no unrestricted clinical access. |
| Technician | Maintain technical and device-related functionality without unrestricted access to medical records. |

Role-based permissions and patient association checks are enforced in the backend. Some workflows in this table are planned rather than fully integrated. Admin and technician accounts are not available through public registration.

## Core modules

| Module | Description | Status as of 9 December 2026 |
| --- | --- | --- |
| Registration and accounts | Patient registration, linked contacts, account validation and profiles | Merged |
| Medical reports | Secure upload, viewing, download, indexing status and retry | Merged; deployment migration pending |
| Role permissions | Centralized access control and patient isolation | Merged |
| Symptom tracking | Temporary, recurring and prolonged episodes with observations and resolution | Backend merged; UI integration pending |
| Chronic pain | Pain scores, characteristics, triggers, mobility and sleep impact, longitudinal summaries | Backend merged; UI integration pending |
| Personalized monitoring | Doctor-configured parameters, units, frequency, ranges and version history | Backend merged; UI integration pending |
| Periodic measurements | Actual readings, schedules, due status, historical trends and range comparisons | In development (PR15) |
| Diagnosis review | Doctor review of clinical information and diagnosis status | Planned |
| Medication management | Medication schedules, adherence and missed-dose tracking | Planned |
| Unified health alerts | Deduplicated alerts, acknowledgment, escalation and notification delivery | Planned |
| AI integration | Contextual retrieval and model-assisted decision support | Partial foundations; integrated workflow pending |
| Role dashboards | Responsive authentication, navigation and role-specific interfaces | Frontend updates pending verification |

### Symptom and chronic pain monitoring

Caregivers can report an episode and record subsequent changes instead of repeatedly creating identical daily entries. The backend preserves observations, distinguishes reported pain scores from carried-forward values, supports recurrence links and retains resolved episodes. Pain summaries use actual recorded observations, not fabricated or interpolated readings.

### Personalized monitoring

Doctors can configure patient-specific requirements for blood pressure, fasting/random/post-meal glucose, HbA1c, thyroid markers (TSH, T3, T4), weight and custom numeric parameters. Configurations support single or multiple components, configurable units, monitoring frequencies, optional doctor-authored ranges and active/inactive status. Version history preserves the context of future historical measurements.

Illustrative patient configurations (not clinical recommendations):

| Patient | Monitoring requirements |
| --- | --- |
| A | Blood pressure |
| B | Blood pressure and glucose |
| C | TSH, T3 and T4 |

### Medical report management

The report workflow separates file access from background indexing. Authorized users can access uploaded reports even if indexing fails. A durable queue tracks processing status and supports retry. Further FAISS reliability improvements are planned under PR03.

### Medication and diagnosis workflows

Planned functionality includes doctor-reviewed diagnoses, clinical notes, prescriptions, personal medication records, caregiver adherence recording and notifications for confirmed missed medication days. Missing adherence records must not automatically be interpreted as missed doses. These workflows are not yet completed.

## AI and research framework

| Component | Purpose | Integration status |
| --- | --- | --- |
| Threshold-based baseline | Deterministic physiological alert rules | Existing logic; preserved |
| RAG | Retrieve relevant medical report context for grounded responses | Existing foundations; reliability improvements pending |
| Groq | Language-model-assisted response generation | Existing integration foundations |
| CNN | Research-oriented physiological pattern analysis | Model integration pending |
| Random Forest | Research-oriented classification and comparative analysis | Model integration pending |

The proposed AI framework must not autonomously diagnose patients, prescribe medication or suppress deterministic emergency alerts. Subjective pain observations and irregular measurements must not be passed into models trained for continuous signals without appropriate validation. Model performance, datasets and comparative results should be documented in the research manuscript and reproducible evaluation artifacts rather than inferred from application tests.

## Hardware

The hardware subsystem uses an **ESP32** controller and multiple health sensors. Hardware components have been tested separately according to project progress reports; full device-to-backend integration remains pending. Exact sensor models, wiring, sampling rates, calibration and device authentication must be documented after hardware integration is verified.

The intended flow is sensor acquisition → ESP32 → authenticated backend ingestion → storage → deterministic monitoring and authorized dashboard display. Device-specific authorization and failure handling are required before deployment.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React, Vite, JavaScript |
| Backend | Python, FastAPI, Uvicorn |
| Database | MongoDB |
| Vector retrieval | FAISS |
| Language model integration | Groq |
| Research models | CNN and Random Forest |
| Hardware | ESP32 and health sensors |
| Testing | pytest, Node.js test runner, frontend production build |
| Development | Git, GitHub, isolated Git worktrees, Docker for synthetic MongoDB testing where available |

## Getting started

These instructions describe the established Windows PowerShell development workflow. Verify the current repository dependency manifests and `.env.example` before installing or deploying. Use synthetic data only for development.

### 1. Clone the repository

```powershell
git clone https://github.com/Sheerin-Rizwana-Y/HealthCopilot_current.git
cd HealthCopilot_current
```

### 2. Configure Python and environment variables

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the backend dependencies using the dependency manifest in the checked-out revision. Create a private project-root `.env` using the repository's `.env.example` as the reference. Configure a dedicated development MongoDB database and any required service credentials.

Never commit `.env`, encryption keys or API tokens. Preserve existing encryption keys when working with previously encrypted records. Do not enable real report uploads or cloud processing of real health information for routine development.

### 3. Prepare MongoDB

Use an isolated development MongoDB instance. Docker is convenient but not mandatory; a compatible local MongoDB installation or authorized isolated development instance can also be used. Do not connect tests to the application database.

Report-management indexes require the documented PR02 migration procedure before deployment. Review `docs/PR02_REPORT_MANAGEMENT.md` if present, or locate the report-management handoff in `docs/`. Use the migration's read-only mode first and apply only to an approved, backed-up database. Review later feature handoffs for any additional index requirements.

### 4. Start the backend

From the repository root:

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

FastAPI interactive documentation: <http://127.0.0.1:8000/docs> (if enabled in the current configuration).

### 5. Start the report worker

In a separate terminal, from the repository root:

```powershell
cd backend
& ..\.venv\Scripts\python.exe -m app.report_worker
```

The API and worker must use the same authorized development database and report/index storage configuration.

### 6. Start the frontend

In another terminal, from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite. Configure the frontend API endpoint according to the checked-out source. New healthcare APIs may be available before their corresponding dashboard controls are implemented.

## Repository organization

Key paths used in the development workflow:

```text
HealthCopilot_current/
├── backend/
│   ├── app/          # FastAPI services, schemas and authorization
│   └── tests/        # Backend automated tests
├── frontend/
│   ├── src/          # React application
│   └── tests/        # Frontend tests
├── docs/             # Requirements, roadmap and PR handoffs
├── .env.example      # Environment configuration reference
└── README.md
```

This is a simplified layout, not an exhaustive inventory. Local virtual environments, private configuration, uploaded reports and vector-index data are not part of the public documentation or distribution.

## Security and privacy

- Enforce authenticated, patient-scoped access on clinical APIs.
- Restrict clinical configuration to authorized doctors and recording to permitted roles.
- Preserve observation and configuration histories; avoid destructive deletion.
- Use idempotency and concurrency protection for applicable write operations.
- Protect report files, contact information and service credentials.
- Keep real patient information out of tests, logs, screenshots and public Git history.
- Back up MongoDB, report storage, FAISS data and encryption configuration separately from Git.

The prototype has not undergone a complete independent security or regulatory assessment. These controls do not establish compliance with any healthcare privacy regulation.

## Testing

Run backend tests only after configuring the isolated synthetic database and reviewing `docs/TESTING_GUIDELINES.md`.

```powershell
# From backend/ with isolated test environment configured
& ..\.venv\Scripts\python.exe -B -m pytest -q

# From repository root
node --test frontend/tests/*.test.js
npm --prefix frontend run build
```

The PR14 handoff reports 92 distinct backend tests passing, 11 frontend tests passing and a successful production build, with one existing dependency warning. These results are feature/regression evidence, not complete system acceptance. New dashboard integration, browser testing, live hardware ingestion and end-to-end AI evaluation remain pending.

## Development roadmap

Checkpoint: **9 December 2026 — 7 of 20 planned PRs merged (35% roadmap progress).** This is a PR-count metric, not a measure of overall functional readiness.

| PR | Feature | Status |
| --- | --- | --- |
| 01 | Registration | Merged |
| 02 | Report management | Merged |
| 03 | FAISS reliability | On hold |
| 04 | User profiles | Merged |
| 05 | Role permissions | Merged |
| 06 | Authentication UI | Pending verification |
| 07 | Logo and sidebar | Pending verification |
| 08 | Patient dashboard | Pending verification |
| 09 | Caregiver dashboard | Pending verification |
| 10 | Family dashboard | Pending verification |
| 11 | Doctor dashboard | Pending verification |
| 12 | Symptom tracking | Merged |
| 13 | Chronic pain | Merged |
| 14 | Personalized monitoring | Merged |
| 15 | Periodic measurements | In development |
| 16 | Diagnosis review | Planned |
| 17 | Medication management | Planned |
| 18 | Health alerts | Planned |
| 19 | AI integration | Planned |
| 20 | System integration and testing | Planned |

ESP32 integration is a separate workstream. Roadmap PR numbers identify planned features and are not necessarily the same as GitHub pull request numbers.

## Contribution workflow

1. Review `AGENTS.md` and the relevant requirements and feature handoffs when available.
2. Start a feature branch or isolated worktree from the latest verified `origin/main`.
3. Implement one coherent feature and preserve existing functionality.
4. Test using synthetic data and document API contracts, limitations and rollback requirements.
5. Review the diff for secrets, unrelated changes and patient data.
6. Open a pull request, obtain review and merge only after required checks pass.

Contributors may submit source patches for review if they cannot run the complete stack locally. Preserve accurate authorship and do not claim tests that were not executed. Git rollback restores code, not database contents or local clinical artifacts.

## Limitations

- Research prototype; not a certified medical device or emergency response service.
- New healthcare backend modules still require frontend integration and acceptance testing.
- Hardware-to-backend integration and complete AI inference are pending.
- FAISS reliability improvements and approved deployment migrations remain outstanding.
- Doctor-authored ranges are contextual metadata; they do not automatically modify emergency rules.
- No clinical efficacy, diagnostic accuracy or regulatory compliance is claimed by this README.

## Project and research information

Repository: [HealthCopilot_current](https://github.com/Sheerin-Rizwana-Y/HealthCopilot_current)

Project name: **LIFORA — Smart Elderly Care Monitoring System**

For implementation details, consult the feature handoffs and development roadmap in `docs/`. Research citation, author affiliations, publication venue and license should be added once confirmed by the project team. No publication acceptance or open-source license is asserted here.
