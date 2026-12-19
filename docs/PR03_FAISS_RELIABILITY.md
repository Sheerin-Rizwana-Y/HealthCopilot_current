## PR03 finalization review - 2026-12-19

Fresh origin/main remains `6173bf9748b9bd26fc9400c404cdcc8cde97f823`; PR18 / GitHub #11 remains MERGED. Owner authorized intended-file staging, commit, push and PR targeting main; no automatic merge or PR19.

Focused source review found no blocking issue in atomic publication, immutable index/metadata consistency, patient cross-process locks/concurrent readers, checksums/configuration, current report ownership, path containment, idempotent publication/status reconciliation, authorized previous-generation recovery, retrieval authorization or Groq failure/cloud restrictions. Missing/corrupt pointers fail safely; legacy access is fail-closed; indexed status is distinguished from availability; local-only embedding loading prevents model downloads. Top-k results are candidates, not clinically verified evidence. PR02 upload/view/download/retry remains compatible. No unsafe pickle loading, required MongoDB migration or automatic legacy conversion.

No implementation fixes or new tests were required. Reused evidence: **132 distinct backend passes, 11 frontend passes, successful production build and database-free self-test**; one existing Starlette/httpx warning. Intended manifest is 23 source/test/documentation files; `git diff --check` passed. Original checkout and FAISS snapshots remain untouched; no patient/application DB access, real external requests or sensitive/generated artifacts included.

Docker cleanup remains **unconfirmed**: inspection of only `lifora-pr02-test-api` failed because the Docker Desktop Linux engine pipe was unavailable. Docker was not restarted and no container/volume was removed.

Remaining limits and safe rollback are documented in [PR03_FAISS_RELIABILITY.md](PR03_FAISS_RELIABILITY.md): separately approved legacy conversion; trusted single-host storage; whole-generation embedding and retained-storage costs; cached embeddings/unpinned weight revision; unverified power-loss durability; authorization race; relevance/prompt-injection limitations. Stop report workers before switching, preserve all reports/sidecars/records/generations, retain the authorized reader or disable retrieval/explain/index writing, never run old writers over the new store, and retain PR17/PR18 rollback protections. Next: owner PR/CI acceptance; PR03 is not counted as merged. No badge claim.

---

# PR03 - FAISS indexing, persistence and RAG reliability

Final handoff: 2026-12-19. Implementation is in isolated `HealthCopilot_pr03`, branch `fix/faiss-indexing`, based on fetched `origin/main` `6173bf9748b9bd26fc9400c404cdcc8cde97f823`. PR18 / GitHub #11 was verified merged (implementation `b37f0e6`). The owner subsequently authorized final review, staging of the intended manifest, commit, push and PR creation. Merge remains prohibited. PR19 has not been started.

## Findings and confirmed causes

PR02 already supplies durable PDF upload, extraction sidecars, report identity/duplicate detection, queued/processing/indexed/failed states, authorized retry, and a separately supervised worker. Report viewing/downloading is independent of indexing. PR05 supplies current-account/session and patient-association permissions. The existing embedding contract is normalized 384-dimensional `sentence-transformers/all-MiniLM-L6-v2`, inner-product FAISS search, and 120-word chunks with 25-word overlap.

The old publisher replaced live `index.faiss` before `metadata.json`. A synthetic reproduction of the original main-branch code injected a metadata-write failure: **2 vectors, 1 metadata chunk, publication marker present**. The marker prevented unsafe retrieval but left the previously usable generation unavailable. Relative RAG roots also resolved against the process working directory; service and CLI launches could select different stores. Loading checked some counts/identity but lacked complete generation checksums, model/configuration compatibility, current report-registry authorization and chunk invariants. A successful publication followed by a report-status failure did not have a validated membership reconciliation path. These are source/synthetic findings, not a diagnosis of uninspected historical patient incidents.

The legacy format uses JSON metadata, not pickle. No real snapshot was inspected. Existing source-blind CLI rebuild/retrieval entry points cannot enforce current report ownership and now fail closed unless the trusted service contract is supplied. This is an intentional compatibility impact.

## Implementation and architecture

`patient_index.py` is the generation store; backend `report_retrieval.py` supplies the current PR02 registry. The trusted worker validates the database report identity, patient existence, uploaded PDF path and full content digest. New extraction caches have an additive `extraction_sha256`; older unhashed caches are not trusted and the verified original PDF is re-extracted. Existing PDF validation/size limits and extraction/chunking are reused. No OCR or new package is added. Empty/unreadable/image-only PDFs do not produce invented evidence or page numbers.

Directory layout beneath the server-configured absolute RAG root:

```text
embeddings/patients/<patient>/
  .pipeline.lock
  CURRENT.json
  generations/<generation UUID hex>/
    index.faiss
    metadata.json
    manifest.json
```

`CURRENT.json` contains schema version 1, patient identity, current and previous descriptors (generation ID and manifest SHA-256). The manifest records patient/generation, timestamp, complete embedding/chunking configuration, vector count and file checksums. Metadata records patient/generation, report references and ordered chunks. Each report reference contains report ID, original filename, full PDF digest and page count. Each chunk records report/patient identity, document digest, stable chunk ID, real page, ordinal, text and source filename. Chunk identity includes patient, report, digest, configuration, page, ordinal and text digest; filenames alone never define identity.

A writer holds a patient-specific cross-process `FileLock`, loads the validated authorized generation, checks membership, builds a unique candidate, writes and flushes its files, validates it, rechecks source authorization and atomically replaces the small publication pointer. Readers load one immutable generation and never combine index and metadata from separate generations. A bounded retry handles Windows pointer replacement sharing violations. The previous validated descriptor is retained. Readers do not wait for embedding work; unrelated patients have separate locks.

This supports a **single host with trusted local storage**, not distributed/network-filesystem locking. The shipped PR02 worker remains one supervised process under its existing process-wide ownership lock; the store also tests concurrent same/different-patient writers. Files are fsynced (Windows index handle opened writable), but directory fsync, sudden power-loss durability and every antivirus/filesystem combination are not claimed. File replacement/interruption and cross-process locking were tested on this Windows host.

## Integrity and bounds

Before serving or publishing, validate manifest/file checksums, supported schema and model configuration, patient/generation identity, readable `IndexFlatIP`, dimension 384, vector/mapping counts, finite normalized vectors, unique chunk IDs, page/ordinal consistency, report provenance and current registry membership. Duplicate JSON keys and conflicting mappings are rejected. Metadata is JSON only; pickle is never deserialized. Paths use trusted configuration, constrained identifiers and containment/link checks. No arbitrary request chooses a storage path.

Limits are 1,000 report rows per patient registry, 100,000 chunks per generation and 256 MiB per checked generation file. Exceeding a limit returns explicit unavailable/capacity, not truncated search results. These are safety bounds, not benchmarked capacity guarantees; validation/reconstruction and whole-generation embedding may consume substantial memory below them. Server ACLs protect the store; checksums detect corruption and are not authentication against an administrator rewriting both content and manifests. Model identifier/dimension/configuration are recorded; installed weight revision is not independently pinned or hashed.

## Idempotency, interruptions and reconciliation

Repeated execution of an already published exact report reference returns its validated generation without extraction or embedding. Patient locking prevents two writers starting from stale state and losing updates. Separate patients may index identical PDFs without sharing metadata. Report status becomes indexed only after successful publication; `index_generation` is additive evidence.

Failure in extraction, chunking, embeddings, index construction, metadata writing or validation leaves the published generation unchanged. A failed first operation retains an explicit empty publication pointer and can retry. Candidate directories and temporary pointer files are retained for controlled investigation, never served by directory scanning. If publication succeeds but the DB status update fails, worker restart/requeue and authorized retry find exact published membership and avoid duplicates. Report files remain viewable/downloadable after failure; error messages are sanitized.

On corrupt current generation, loading may use only the pointer's verified compatible previous generation and only when every referenced report is still authorized. It never uses another patient's store, blindly scans old directories, repairs a pointer automatically or resurrects deleted/access-revoked sources. A corrupt/missing pointer or no safe previous generation produces explicit unavailable. A previous generation can lack newer reports: diagnostics expose missing indexed report IDs rather than rewriting their historical status or claiming complete availability. Recovery does not automatically reconstruct those reports. A legitimate empty generation, no publications, pending reports, and corrupt storage remain distinct.

No automatic deletion/retention runs. Every successful update currently re-embeds all retained chunks, and previous/failed candidates accumulate. A future owner-approved retention procedure must preserve current/previous descriptors, account for readers and audit/recovery needs, and never infer deletion permission from age alone.

## Authorization and RAG behavior

Both new endpoints use PR05 `reports.read` and current patient ownership/association. Patient, assigned caregiver, linked family and assigned doctor have scoped access; admin and technician do not gain clinical access. Active account, approval state, token version and current patient access are rechecked after retrieval. Report membership is checked against the current registry before/after expensive work. Explain integration additionally rechecks source access before and after provider execution. Background indexing accepts a trusted database record/registry, not a public filesystem path.

No raw errors, paths, vectors or credentials are returned. Authorized chunks are clinical data and must not be logged or exposed in technician diagnostics. There is no unrestricted administrative rebuild endpoint. Authorization checks across MongoDB, filesystem and a remote provider cannot be one atomic transaction; revocation after the last check remains a race. Later requests always re-evaluate access.

The Groq prompt and existing cloud opt-ins are preserved. Missing retrieval does not invoke the provider or pretend reports were retrieved. Explain distinguishes unavailable evidence (503) from provider failure (502); authorization HTTP errors remain authorization errors. Retrieval-only endpoints never call Groq. Real-data cloud transmission remains disabled by default, and no external AI test request was sent. Local embedding loading uses the installed cache only; missing cache fails explicitly without downloading. Synthetic opt-in tests and mocked provider errors/timeouts cover the boundary. Untrusted extracted text remains data; this work does not claim a general prompt-injection solution.

## API and PR19 service contract

Authenticated endpoints:

- `POST /api/v1/patients/{patient_id}/report-retrieval`: `{ "query": "What does the synthetic report record?", "top_k": 3 }`. Query must be nonblank and at most 2,000 characters; strict integer top_k is 1-10. Unknown fields are rejected.
- `GET /api/v1/patients/{patient_id}/report-index`: same availability/membership envelope, empty items, no embedding/provider call.

Illustrative synthetic success (digest/ID values shortened only for readability):

```json
{
  "state": "success",
  "generation_id": "<32 hex characters>",
  "recovered": false,
  "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
  "report_states": {"indexed": 1},
  "membership_complete": true,
  "missing_indexed_report_ids": [],
  "reason": null,
  "items": [{
    "patient_id": "SYN-001", "report_id": "synthetic-report",
    "document_id": "<64 hex PDF digest>", "chunk_id": "<64 hex chunk digest>",
    "page": 1, "ordinal": 0, "text": "Synthetic evidence only",
    "source_file": "synthetic.pdf", "score": 0.75,
    "generation_id": "<32 hex characters>"
  }]
}
```

Availability states are `success`, `no_indexed_documents`, `no_relevant_evidence`, `index_unavailable`, and `retrieval_failure`. Queued/processing/failed reports are visible separately in `report_states`. On failure items is empty and membership is unknown (`membership_complete: false`, `missing_indexed_report_ids: null`). Reason is a sanitized code such as `legacy_import_required`, `embedding_unavailable`, `source_access_changed` or `checksum_failed`. A valid fallback may return success with `recovered: true` and an incomplete membership list. Do not equate indexed database state with current searchability. Availability states use HTTP 200 envelopes; invalid request 422, invalid/stale authentication 401 and unauthorized access 403 follow existing conventions.

Scores retain normalized inner-product semantics with no new cutoff or clinical confidence claim. `no_relevant_evidence` means no candidate returned; a nonempty index ordinarily returns top-k candidates even for unrelated queries. PR19 must not treat a candidate or score as verified clinical relevance. Call `retrieve_authorized` with the authenticated user and patient scope; never expose raw `core.load/search` as an unauthenticated service. Keep report/chunk/page/generation provenance in citations. The internal synthetic verification flag is removed from public responses.

PR19 integration is deferred. It must independently authorize PR12-PR18 structured sources, preserve verification/correction/invalidated states and private clinical-note visibility, and distinguish missing data from evidence. Do not automatically embed these collections or broaden report permission into unrestricted clinical-note access. No CNN, Random Forest, LSTM, training data, emergency threshold/state or PR18 routine worker change is included.

Frontend integration remains deferred: show loading, empty/pending, unavailable/retry and recovered/incomplete evidence distinctly; retain report view/download during failure. Clear patient evidence on patient switch/logout and handle 401/403 before rendering cached chunks. Never convert retrieval failure into a source-backed answer. Existing frontend sources are unchanged.

## Legacy compatibility and controlled migration plan

No required MongoDB schema/data migration or new index is introduced; new extraction digest and generation fields are additive. Existing valid legacy index pairs are **preserved but not automatically served or converted**. This requires a deployment decision before enabling RAG over an existing legacy store. Old CLI build/retrieve/update operations that bypass the report registry now fail closed; use the authenticated backend/trusted worker contract.

Separately approved conversion must stop old writers, inventory metadata without unsafe pickle loading, verify current report ownership/content/model compatibility, preserve the original root unchanged, and choose a new separate trusted root. Rebuild candidate generations from authorized verified uploaded PDFs (or integrity-verified extraction), validate them and publish through the trusted store. Exact membership makes retry idempotent. Reconcile status through controlled worker/retry operations rather than rewriting all production rows. If ownership/content/model evidence is unavailable, remain unavailable and require manual recovery. This task supplies the safe primitive and plan, not an unrestricted bulk migration command; no actual index was migrated.

## Configuration, operations and rollback

Reuse the existing environment and dependencies. `LIFORA_RAG_ROOT` defaults to project-root `rag-llm`; a relative configured value is now anchored to PROJECT_ROOT consistently across launch directories. Prefer an explicit absolute dedicated root at deployment. Keep existing upload/database configuration, `REPORT_WORKER_POLL_SECONDS`, and Groq/real-data opt-ins unchanged. No `.env.example` addition is needed. No real environment file is part of this change.

From backend, the existing supervised worker command is `..\.venv\Scripts\python.exe -B -m app.report_worker` when the environment is colocated at the project root; this worktree instead explicitly reused `..\HealthCopilot_current\.venv\Scripts\python.exe`. Do not start it against application data without separate deployment authorization. Use authenticated `report-index` for scoped diagnostics. Database-free safe verification from the worktree root:

```powershell
& '..\HealthCopilot_current\.venv\Scripts\python.exe' -B rag-llm/src/verify_patient_index.py --self-test
```

This command accepts no existing index path, creates temporary synthetic vectors and makes zero database/cloud calls.

Rollback: stop the report worker and prevent concurrent old/new writers. Preserve uploaded PDFs, sidecars, report rows/statuses and all generation/pointer history. Do not delete new additive fields. An older reader cannot safely interpret the generation layout and may serve stale legacy flat files: retain the PR03 authorized generation reader, or disable retrieval/explain/index writing before rolling back application code. Do not let old writers overwrite a new store. Restore a separately validated authorized backup/root only through approved recovery, and verify current source access again; never automatically replay or import untrusted metadata. Report view/download can remain enabled under existing PR02 protections. Rolling back farther must also preserve PR17 safe medication projections/structured-event guards and PR18 notification-history/worker rollback rules. No rollback or migration was executed.

## Verification evidence

All database tests used random synthetic databases on isolated `lifora-pr02-test-api`, localhost port 27028, tmpfs storage and no mounts. FAISS used temporary directories and synthetic PDFs. Existing environment/dependencies were reused; no production DB, actual report/snapshot, external provider request or package installation was used.

From backend, explicit existing Python `D:/FINAL YEAR PROJECT/healthcopilot/HealthCopilot_current/.venv/Scripts/python.exe -B`, with `LIFORA_TEST_MONGO_URI=mongodb://127.0.0.1:27028`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`:

```text
-m pytest tests/test_faiss_reliability.py tests/test_report_retrieval.py tests/test_reports.py tests/test_permissions.py ../rag-llm/src/test_phase3_security.py -q --tb=short -p no:cacheprovider
```

With `LIFORA_TEST_MODEL=1`: **131 passed, 0 failed/skipped, 130.11s**. Includes cached real MiniLM offline embedding, worker interruption/restart and fresh-process retrieval. After the final relative-root/lock-path and diagnostics checks, affected rerun:

```text
-m pytest tests/test_faiss_reliability.py tests/test_report_retrieval.py ../rag-llm/src/test_phase3_security.py tests/test_reports.py::test_pipeline_lock_excludes_second_process -q --tb=short -p no:cacheprovider
```

**88 passed, 0 failed/skipped, 41.94s**. One additional root-resolution test makes **132 distinct backend cases with passing evidence**, not 219 distinct tests. Both runs reported one existing Starlette/httpx deprecation warning; no dependency change was made.

Earlier development results are retained honestly: initial core run 28 failed/12 passed because Windows fsync rejected a read-only index handle; fixed writable handle, then 40 passed. Initial API run 25 passed/1 failed because a new test expected the wrong existing retry response envelope; fixture corrected. A final-run command named a nonexistent test selector and collected no tests; the corrected command above passed. No unresolved test failures remain.

Coverage includes corruption/missing files/model/patient mismatches, empty indexes, interrupted construction/publication/status update, verified previous generation, revoked sources, duplicate execution, concurrent writers/readers, process locks, traversal/legacy rejection, all six roles, stale sessions/associations, report failure/view/download/retry, missing evidence and mocked provider failure/timeout. See executable tests for exact cases; no claim of hardware/power-loss or distributed acceptance.

Frontend run once each: `node --test frontend/tests/*.test.js` **11 passed, 0 failed/skipped (249.03ms)**; `npm.cmd run build` from frontend **passed, 292 modules (5.12s)**. Existing dependencies were reused by junction; no frontend source changes. Database-free self-test passed; OpenAPI generation passed (93 paths). Emergency, PR18 and model-training suites were not rerun because their source/behavior was not changed. Final `git diff --check`, Python AST syntax validation and whitespace checks passed across the 23 intended source/test/documentation files, including untracked additions. Git emitted only LF-to-CRLF conversion notices. The index is unstaged. Original checkout status matches its pre-existing owner changes and unavailable snapshot paths; those paths were not opened or modified. At final cleanup, stopping the synthetic container could not connect because the Docker Desktop Linux engine pipe was absent; no engine was restarted and container stopped-state could not be independently confirmed.

## Changed files

- Backend: `app/config.py`, `app/main.py`, `app/permissions.py`, `app/report_worker.py`, new `app/report_retrieval_api.py`, `app/services/rag_service.py`, new `app/services/report_retrieval.py`, `app/services/reports.py`.
- Tests: new `backend/tests/test_faiss_reliability.py`, new `backend/tests/test_report_retrieval.py`, `backend/tests/test_reports.py`, `rag-llm/src/test_phase3_security.py`.
- RAG: `rag-llm/src/build_index.py`, `pipeline_lock.py`, `retrieve.py`, `update_knowledge_base.py`, new `patient_index.py`, new `verify_patient_index.py`.
- Documentation: this file, `PROJECT_PROGRESS.md`, `DEVELOPMENT_ROADMAP.md`, `TESTING_GUIDELINES.md`, `GITHUB_ACHIEVEMENTS.md` under docs.

## Manual acceptance checklist and remaining limits

- [x] Verify PR18 merge/base and isolated branch; preserve original checkout and snapshots.
- [x] Synthetic persistence/restart, failures, idempotency, concurrency and authorization evidence.
- [x] Report viewing/retry compatibility; frontend tests/build once; no live external requests.
- [ ] Owner review and separate staging/publication approval.
- [ ] Deployment approval, dedicated trusted local storage/ACLs and cached model provisioning.
- [ ] Approve any legacy import/recovery; do not deploy assuming transparent legacy compatibility.
- [ ] Frontend acceptance for evidence states and patient-switch clearing.
- [ ] Future approved retention/capacity planning and model-revision pinning.

Remaining limits: single-host local filesystem; serialized shipped worker; whole-generation re-embedding and validation cost; bounded registry/files/chunks; retained candidate storage growth; local model cache required; no OCR; no automatic legacy conversion or status backfill; no general clinical relevance/prompt-injection guarantee; cross-system revocation race and unverified power-loss durability. PR19 is not implemented. No merged-feature or badge claim is made for PR03.
