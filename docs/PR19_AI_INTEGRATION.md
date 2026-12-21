# PR19 - AI integration and research framework verification

## PR19 finalization review - 2026-12-21

Owner approved intended-file staging, commit, push and a PR targeting main; merge and deployment remain prohibited. Fresh origin/main is `828cef3805ff36fb36d842501e180d26736a621c`; PR03/#12 and PR18/#11 remain MERGED. Focused review found no blocking issue and required no implementation fixes. Current role/session/patient checks, source-filtered clinical notes, authorized PR03 retrieval, bounded coverage, before/after-provider revalidation, strict citation IDs, untrusted evidence separation, cloud flags and the legacy clinical-context guard remain enforced. Prompt instructions and citation checks do not establish semantic or clinical correctness; the documented cross-system revocation race remains.

Both saved fall-model files are byte-identical to reviewed tracked main versions and match their fixed digest pins. CNN-LSTM is one classifier; RF is independent; RAG is separate; no trained fusion or ensemble is claimed. Both fall inputs require 400 samples at 200 Hz, six physical-unit motion channels. Training preprocessing parity, numeric/nonfinite handling, fixed artifacts, default-disabled no-load behavior and sanitized failure states were reviewed. No physiological/subjective inputs feed these classifiers. Model execution is bounded per process but has resource-contention risk and no hard inference-kill timeout. Emergency rules and routine notification processing remain independent and unchanged.

Reused unchanged-code evidence: **408 distinct backend passes, 11 frontend passes, successful production build, actual saved RF/CNN-LSTM inference and actual offline MiniLM embedding**. No tests rerun; one existing backend Starlette/httpx warning remains. Prior synthetic MongoDB shutdown is confirmed evidence; Docker was not restarted during finalization. Exact 16-file manifest and `git diff --check` verified; no actual environment files, records, snapshots, credentials, generated artifacts or unrelated owner changes are included. Original checkout and research artifacts remain preserved.

No MongoDB migration, new clinical collection or automatic legacy conversion. Research limitations remain: absent raw/prepared evaluation data and aligned baseline/enhanced protocol; CNN-LSTM README provenance discrepancy and title omission of LSTM; unverified target sampling/placement/calibration; no accuracy/improvement claim from synthetic inference; pending relevance/prompt-injection evaluation, dependency reproducibility and model-cache provisioning. Rollback disables research/cloud flags and drains affected API processes while preserving clinical data/uploads/generations/artifacts and PR03 authorization, PR17 guards and PR18 notification rollback protections. No actual provider request or production activation. Next: PR/CI and owner acceptance; PR19 is not counted as merged, no badge claim, and PR20 is not started.

---


Implementation began 2026-12-19; handoff updated 2026-12-21. Isolated `HealthCopilot_pr19`, branch `feat/ai-integration`, base `828cef3805ff36fb36d842501e180d26736a621c`. GitHub PR03 #12 and PR18 #11 were verified MERGED after fetching origin/main. Twelve roadmap features are merged; PR19 is not committed/published/merged. Original checkout, existing worktrees, research artifacts and FAISS snapshots are preserved. No PR20 work.

## Architecture findings and research consistency

PR03 already provides authorized MiniLM/FAISS generation retrieval, current report ownership, integrity checks, atomic publication and compatible previous-generation recovery. Groq is an optional remote explanation provider. The old explanation route used reports plus legacy symptoms/history, not the new PR12-PR18 services. Existing `ml_service` looked under `models/`, while actual research artifacts are under `ml-model/`, and correctly did not claim active inference.

The actual neural network is **CNN followed by LSTM within one CNN-LSTM classifier**. Three Conv1d/BatchNorm/ReLU/MaxPool blocks extract a sequence, then LSTM and a linear head produce one logit. Random Forest is a separate fall classifier using eight window statistics. There is no trained CNN-to-RF pipeline, learned fusion or ensemble. RAG is separate from both classifiers. LSTM is present and essential to this saved neural model, not an absent or standalone runtime component.

The current requested title, "Enhancing Threshold-Based Alerts in Smart Elderly Care Monitoring using a RAG-CNN-Random Forest Framework: A Comparative Study with Baseline Alerting Systems," therefore describes an intended research framework, not an already demonstrated integrated alert improvement. It omits the saved model's LSTM component. The old master specification includes LSTM. No architecture or paper was changed to conceal this difference. PR19 connects independent research inference and authorized explanation services, while deterministic emergency rules remain authoritative. It does not establish that AI reduces false alerts or improves clinical outcomes.

The CNN-LSTM README says no real SisFall training has run, but its tracked checkpoint and training history identify `data_source=sisfall`; the stored comparison report also describes SisFall. This is an existing documentation discrepancy. Artifact metadata is evidence of what the artifact claims, not independent proof of training provenance or accuracy. Existing research files remain unchanged.

## Model inventory

| Model | Artifact available | Dependency available | Loads successfully | Actual inference passed | Backend connected | Evaluation evidence | Remaining blocker |
|---|---|---|---|---|---|---|---|
| MiniLM embedding | Existing local cache | Yes, sentence-transformers 5.7.0 / FAISS 1.15.1 | Yes, offline | Yes, synthetic sentence -> [1,384], finite, norm 0.99999994 | Existing PR03 authorized retrieval, reused | Retrieval software tests; no new relevance evaluation | Cache provisioning, unpinned weights, relevance not clinically validated |
| Fall Random Forest | Tracked 7,049,261-byte joblib | Yes, sklearn 1.9.1 / joblib 1.6.0 | Yes, no version warnings | Yes, real artifact on synthetic physical window | New fixed-contract adapter/API, default disabled | Existing SisFall reports/grouped CV; not recomputed | Same-sample threshold comparison and target-device validation absent |
| CNN-LSTM (CNN component) | Tracked 251,353-byte checkpoint | Yes, torch 2.14.1 | Yes, weights_only=True | Yes, real checkpoint -> one probability | Same default-disabled adapter, independent of RF | Stored held-out comparison; not independently reproduced | Training README discrepancy, missing evaluation data, target-device validation |
| LSTM component | In that same checkpoint | Same PyTorch | Loaded with CNN-LSTM | Exercised by same actual forward pass | Same classifier, not a separate model | Same evidence/limits | Do not describe as a separate verified classifier |
| Experimental vitals-risk RF / sepsis / XGBoost alternatives | Vitals baseline joblib and research scripts exist; other experimental paths differ | Not exhaustively runtime-probed | Not claimed | Not claimed | Not connected; preserved disabled | Existing threshold-supervised baseline metrics and research scripts | Different tasks/pseudo-labels; not interchangeable with fall detection or clinical emergency outcomes |
| Groq | Remote service, not a local model artifact | Existing SDK available | Not a local loading operation | No live request made | Optional existing and additive provider paths | Mocked transport/response tests only | Explicit cloud approval/configuration and independent output evaluation |

Source code, artifact presence, dependency presence, successful loading, preprocessing parity, actual inference, backend connection and independent evaluation are distinct claims. Only the first seven have direct software/runtime evidence for the two fall classifiers; PR19 does not independently recompute research performance.

Installed packages reused: torch 2.14.1, scikit-learn 1.9.1, numpy 2.5.3, pandas 2.3.3, joblib 1.6.0, PyYAML 6.0.3, sentence-transformers 5.7.0. No installation/download/retraining. Older root requirements pins differ from this existing environment; do not claim those pins were installed or verified here.

## Trusted artifact boundary and exact input contracts

Before first deserialization, both local files were compared byte-for-byte with their tracked HEAD blobs. The backend only accepts fixed repository paths and exact reviewed SHA-256 identities:

- RF: `f9499adccc1b0ca75898f111afa253c5672a6990ff9466ca8af86004cb30fa51`.
- CNN-LSTM: `0d68eaa6410d9610fecc19f0fff26cca8460b13694d2f3d700fe2056a4ad35b6`.

Joblib has code-execution risk: it is loaded only after this fixed-artifact trust check, from the same validated bytes in memory. Never permit request-supplied paths/artifacts or treat a checksum supplied with an untrusted upload as trust. A replacement artifact requires reviewed provenance, contract/tests and an explicit code change to its pin. PyTorch uses the existing architecture loader with `weights_only=True`. Trusted source code and local server ACLs remain part of the boundary. No patient index pickle loading is introduced.

Both fall classifiers require **400 uniformly sampled observations at 200 Hz (2 seconds)** with six physical-unit channels in exact order: `adxl_x, adxl_y, adxl_z, gyro_x, gyro_y, gyro_z`; units `g,g,g,deg/s,deg/s,deg/s`. The new API accepts this six-channel contract only. No guessed features, inferred gyro, interpolation, raw-count conversion or resampling. The caller declares sampling rate; the API cannot independently attest acquisition cadence or sensor calibration. Current physiological API records contain HR/SpO2/temperature/event flags, not this IMU sequence, so they are never automatically fed into these classifiers. Irregular PR15 measurements, symptoms, notes and medications are not classifier features.

RF feature order: `acc_mean, acc_std, acc_min, acc_max, acc_range, gyro_mean, gyro_std, gyro_max`, derived from Euclidean ADXL/gyro magnitudes in physical units. Standard deviation uses **ddof=1**, matching pandas training. No scaler was trained for this classifier. Package feature names/count (8), sampling/window metadata and class mapping [0=ADL,1=fall] are validated. The saved 200 trees are unchanged; `n_jobs=1` bounds execution. Prediction uses the model's original class decision (ties retain sklearn behavior); probabilities are model outputs, not calibrated clinical confidence.

CNN-LSTM input is float32 [batch,6,400]. Per-channel z-score uses saved training means/stds; no recomputation on patient input. Validate channels, window/rate, positive finite normalization vectors, label map, training-source metadata and threshold. Existing architecture is 3 convolution blocks (32/64/64, kernels 7/5/3, pool 2), LSTM hidden 64, then linear 32 -> 1. Sigmoid produces [1]; saved threshold is 0.9030670523643494. No random-weight replacement or training occurs. Loading constructs the architecture and replaces all state with strict saved weights before inference.

Actual database-free synthetic smoke used 400 samples `[0,0,1,0,0,0]`: RF returned ADL/P(fall)=0.0; CNN-LSTM returned ADL/P(fall)=0.010138788260519505. Output shape [1] for each. Observed cold import/load/inference times were 2.8003s RF and 3.5327s CNN-LSTM in that run; these are single software smoke observations, not latency benchmarks or accuracy results. A first exploratory RF call with saved n_jobs=-1 hit Windows sandbox thread-pool permission error after successful loading; the bounded adapter then passed actual inference. CNN-LSTM initial probe took 0.2238s excluding framework import. Timing scopes differ and must not be compared as performance improvements.

Cached MiniLM verification used HF_HUB_OFFLINE=1 and TRANSFORMERS_OFFLINE=1, local_files_only=True, and one synthetic sentence: [1,384], finite normalized vector; cold operation 64.7963s under concurrent test load. No report, existing index or cloud request was used.

Research execution is one nonblocking semaphore slot per API process, one window per request, RF one job. Busy requests return an explicit state; there is no queue or automatic retry. Neural execution uses CPU and the installed framework's threading. No hard OS-level kill timeout is claimed. This is not connected to ingestion or emergency workers; deploy research on separately provisioned capacity if resource contention matters. Model cache holds fixed artifacts only, never patient inputs/results. Diagnostics distinguish not_probed from latest process-local inference evidence.

## Authorized context integration

`ai_context.py` reuses PR03 `retrieve_authorized` and read implementations from PR12-PR18. It does not copy collections, embed structured records, recompute a competing medication streak or mutate clinical state. Fresh PR05 account/approval/token-version/current patient scope checks occur before and after assembly. The entire selected source packet is reassembled/rechecked before provider execution and again before returning, including note visibility. A changed, revoked or newly unavailable source produces 409 or authorization failure, never stale derived text. Revalidation ignores only moving display `as_of` and `duration_seconds`; record versions, text, verification, corrections and applicability remain checked. No cross-user/patient answer cache.

Context sources:

- Profile: minimal already-authorized patient identity fields only; no owner account secrets, contact decryption or unrestricted self-profile access.
- Vitals: actual recorded HR bpm, SpO2 percent, temperature C, fall flag, source and signal quality; no normal-value imputation. Missing fields remain null.
- Reports: PR03 generation/chunk/report/page provenance and availability states. Recovered, membership_complete and missing_indexed_report_ids remain explicit.
- Symptoms: current episode status plus first 20 immutable observations; coverage label identifies omitted history. Carried snapshot values are not automatically new observations.
- Pain: PR13 actual reported-score summary for the requested observation window. Missing scores remain absent; no interpolation or continuous-trend claim.
- Monitoring: current doctor configuration/version and authoritative PR15 schedule, at most seven periods of the applicable version. Future/inactive/as-needed/unsupported states stay distinct; historical backlog is not exhaustive.
- Measurements: latest six actual entries within the UTC window, each with its immutable configuration version/snapshot, component units, context, period, actual and entered timestamps. No cross-version/unit/fasting/random/post-meal aggregation.
- Conditions: current verification and separate clinical status, original report, last review and last three version decisions. Legacy history remains explicitly legacy_unverified; doctor-authored legacy category alone never confirms it.
- Notes: PR16 visibility query before pagination and revalidation. author_only only to its currently assigned author; patient notes to owner/assigned doctors; care_team to authorized care roles. Private text never enters an unauthorized prompt/citation.
- Medications: PR17 source/category, current course/version, complete schedule/dose/units, authoritative full-course adherence/streak summary and bounded actual adherence snapshots. Missing is not Missed; reporting completeness is not adherence percentage. The exact four-confirmed-daily-calendar-days-v1 policy is reused. Legacy entries stay unverified; medicine-box events are not used.
- Alerts: PR18 safe public clinical projections and last stored evaluation states. No recipient delivery/contact data or another user's read state. Corrected/invalidated state is retained. An acknowledged alert is not resolution, and stale/incomplete/failed evaluation never proves normal health. Reading does not evaluate, create, resolve, invalidate or deliver events.

Sources receive request-local C1..C24 citation IDs, source module, actual record identifier and record version where applicable; underlying snapshots retain observation/entry timestamps and provenance. Linked configuration/condition IDs are not substituted for a measurement/medication's own record identity.

## Selection, coverage and relevance

Callers may select up to four topic categories. Otherwise a documented lightweight keyword selector chooses matching categories (at most four), defaulting to conditions/symptoms/measurements/medications. This is routing, not medical classification. It does not prove records match an entity named in a question. Structured lists are bounded first pages, not exhaustive search; report selection is top-k. The response discloses categories/coverage so clients can request focused source views rather than treating omissions as absence.

At most six sources per topic, three report chunks, 20 observations per episode, three condition decisions and six adherence reports per medication. Request window is 1-90 days (default 7). UTC half-open actual-observation windows apply to vitals, measurements, pain observations and alert creation; conditions/notes/configurations/current episodes are current-state selection. Medication summaries are full-course, while adherence history uses the selected calendar-date range under each medication's local-date semantics. Metadata explicitly labels these scopes. PR17/PR18's own bounds/failure rules remain authoritative.

An individual source over 14,000 JSON characters is omitted with explicit incomplete coverage and oversized count; it never silently suppresses other selected records. Total context over 80,000 JSON characters returns 422; no silent whole-packet truncation. Sources can be missing, failed, unavailable or partial; these are never normal findings. `evidence_state` separately identifies available_selected_scope, partial_evidence, no_available_evidence or evidence_unavailable.

Relevance handling intentionally makes no arbitrary similarity cutoff: preserve PR03 scores, label all report results as unverified candidates, disclose incomplete recovered membership, and instruct explanations to qualify insufficient/relevant evidence. No probability or clinical-relevance validation is inferred from a top-k match. This is a conservative uncertainty strategy, not a validated relevance classifier. Clinical and semantic review remain necessary.

## Provider, privacy and safeguards

New explanation API defaults to **local**: returns the authorized structured packet with a deterministic availability statement and citations, not an offline LLM or invented medical narrative. Provider mode requires both existing ALLOW_CLOUD_LLM and ALLOW_REAL_DATA_TO_CLOUD_LLM plus Groq configuration. New structured context has no text-marker-based synthetic bypass. Flags remain disabled by default and were changed only in isolated mocked tests. No actual clinical/synthetic provider request was sent.

Provider timeout 35s, max_retries=0, at most two in-flight provider calls per process. No tool/function actions are exposed. Question/context are serialized into an explicitly untrusted user evidence envelope separated from fixed system instructions. Query <=2000 nonblank characters; response <=12000 characters, summary <=6000 and <=24 citations. Strict JSON structure rejects extra fields and invalid/unknown citation IDs (including bracketed unknown IDs in prose). Missing key, disabled transmission, timeout, transport failure and invalid output have sanitized availability states; no raw provider bodies, prompts, clinical content or credentials are logged.

Source identifiers/structure checks do not prove semantic support. Prompt injection can still influence wording, and a provider can produce an incorrect interpretation despite valid citations. All generated interpretation is labelled non-authoritative; no authoritative diagnosis, prescription, record update or alert action can execute through these APIs. Render text safely and require clinical review; do not claim universal injection prevention.

Existing `/explain` remains compatible. It now exposes PR03 report coverage metadata, labels top-k uncertainty and rechecks legacy symptom/history snapshots as well as report access before/after Groq. Separate legacy clinical context cannot use a report marker to bypass the real-data cloud gate. Its existing report-only synthetic demonstration gate remains; PR19 new structured provider mode requires both explicit flags. Legacy caller error contracts remain 403 privacy, 503 retrieval and 502 provider/output failure.

## API and frontend handoff

All endpoints use existing bearer sessions, centralized route permissions and no-store behavior.

| Endpoint | Permission/input | Output |
|---|---|---|
| POST `/api/v1/patients/{patient_id}/ai/context` | medical.read, own/linked/assigned scope; ContextRequest | Authorized bounded context packet; no provider |
| POST `/api/v1/patients/{patient_id}/ai/explanations` | Same; ContextRequest plus mode local/provider | state, provider_state, evidence_state, interpretation_status, answer, context, limitations |
| POST `/api/v1/patients/{patient_id}/ai/research-inference` | Care role, current patient scope; fixed ResearchWindow | disabled/busy/invalid/insufficient/available/partial_or_unavailable; per-model actual outputs only on success; alert_eligible=false |
| GET `/api/v1/ai/operations` | Admin/Technician system permission only | Aggregate artifact/dependency/process-local runtime states, contract and flag presence; no clinical context |
| Existing `/patients/{patient_id}/explain`, `/report-retrieval`, `/report-index` | Existing contracts | Preserved with additive limitations/coverage |

ContextRequest example:

```json
{"question":"How has the recorded knee pain changed?","topics":["pain","symptoms"],"days":30}
```

Topics: profile, vitals, reports, symptoms, pain, monitoring, measurements, conditions, notes, medications, alerts. Extra fields and duplicate topics rejected. Provider request adds `"mode":"provider"`; local is default.

Illustrative envelope (source data abbreviated):

```json
{"state":"local_summary","provider_state":"not_requested","evidence_state":"partial_evidence","interpretation_status":"non_authoritative","answer":{"summary":"Authorized recorded evidence is listed by source. Missing or incomplete categories remain unknown.","citations":["C1"]},"context":{"patient_id":"SYN-A","selection":["reports"],"sources":[{"source_id":"C1","module":"reports","record_id":"synthetic-chunk","record_version":null,"data":{"report_id":"synthetic-report","generation_id":"synthetic-generation","page":1,"text":"Synthetic evidence"}}],"availability":{"reports":{"state":"success","recovered":true,"membership_complete":false,"missing_indexed_report_ids":["newer-report"],"relevance":"not_clinically_verified"}}}}
```

ResearchWindow requires `samples` as exactly 400 six-value finite numeric rows for inference; fewer yields insufficient_samples. Include exact `channels`, `units` and `sampling_rate:200`. No path/model name is accepted. Boolean/nonfinite/wrong-shape input is rejected; disabled endpoint returns disabled without loading models. An actual available result contains model identity via pinned artifact SHA, label, probability, operating threshold, output shape, observed latency and experimental/alert_eligible fields. Unavailable results contain no invented probability. Do not label disabled or simulated test outputs successful inference.

401 inactive/stale session; 403 role/current scope; 409 source changed during explanation; 422 validation/context bound. Provider/retrieval/model availability is explicitly represented in result envelopes; source-level failures do not become a successful explanation from missing evidence. Cold model loading can take seconds or more; no latency SLA. Existing underlying source query bounds also apply. No API performs a migration or index rebuild.

Frontend integration is deferred until PR06-PR11 review. Display sources and actual timestamp/version/verification labels, partial/recovered coverage, unknown/missing outcomes and research-only prediction labels. Distinguish provider unavailable from retrieval unavailable. Loading is not empty evidence. On 401/403 clear clinical context before rendering; on 409 discard answer and request fresh context. Clear all AI responses/citations on patient switch/logout and discard stale asynchronous results. No shared response cache. Show provider interpretations separately from recorded facts and never turn research labels into emergency controls.

## Research comparison evidence and blockers

Existing `compare_models.py` compares RF and CNN-LSTM on identical prepared SisFall windows, subject-disjoint 26/6/6 split with seed 42, fixed estimated peak-impact fall windows and train-only normalization. It supports default 0.5 and validation-selected operating points. Existing comparison/training/CV reports were read as historical artifacts, not recomputed or endorsed. The comparison's "as deployed" RF wording does not mean backend emergency deployment; prior backend was disconnected.

The requested threshold-baseline versus enhanced framework comparison cannot validly be computed here: the isolated worktree lacks raw/prepared SisFall evaluation data, and existing deterministic physiological alerts consume HR/SpO2/temperature and a supplied fall flag rather than the same labelled six-channel fall windows. No approved enhanced fusion rule, common outcome definition or aligned threshold baseline exists. RAG explanation quality is also a different outcome from fall classification. Combining these stored metrics would be misleading. The vitals baseline's labels are threshold-supervised/pseudo-labels, not independent clinical outcome validation; its existing high metrics do not establish improved clinical alert performance.

Reproduction plan (requires separately approved research data/protocol): verify dataset provenance and hashes, retain original subject split/ground truth/window rules, reproduce the existing RF-vs-CNN-LSTM comparison into a new output directory, and define a clinically reviewed same-input/same-outcome baseline/enhanced decision policy before any threshold comparison. Use identical eligible held-out samples and report unsupported samples/coverage separately. Do not tune on test labels or use these synthetic smoke inputs for performance. Existing scripts may write outputs and load artifacts; do not run training/download/evaluation against original paths automatically. No IEEE paper, dataset, metrics, weights, preprocessing or threshold was modified.

## Operations, deployment and rollback

New `.env.example` entry: RESEARCH_INFERENCE_ENABLED=false. Existing cloud flags retain defaults. No required MongoDB migration, new clinical collection/index or legacy FAISS conversion. No dependency installation. Production activation, cloud transmission and research promotion require separate review.

Database-free actual model smoke from the worktree backend directory:

```powershell
& '..\..\HealthCopilot_current\.venv\Scripts\python.exe' -B -m app.services.research_models
```

The command uses only fixed reviewed artifacts and synthetic in-memory input, prints no patient data, returns nonzero if a model is unavailable, and does not connect to MongoDB or a provider. `ai/operations` reports technical status without loading weights; `not_probed` must not be displayed as `ready`. Current patient FAISS availability remains the authorized PR03 report-index API. Embedding cache existence alone is not a successful inference claim; the actual offline probe above supplies this run's evidence.

Rollback: disable research inference/cloud flags and stop/drain affected API processes before switching. Preserve all clinical records, model artifacts, uploads/sidecars and generations. PR19 adds no persisted predictions/context and requires no destructive rollback. Retain PR03 authorized generation readers and safe indexing boundaries; do not run older writers over generation storage. Preserve PR17 safe medication projections/structured-event guards and PR18 worker/unknown-delivery rollback protections. Do not activate/stop unrelated notification services as part of this work. No deployment/rollback was executed.

## Verification

All database tests use random synthetic databases on the verified `lifora-pr02-test-api` mongo:7 container: only 127.0.0.1:27028, tmpfs /data/db and /data/configdb, no mounts. Docker was initially unavailable; the owner explicitly approved startup. No unrelated container was accessed. At completion, identity/tmpfs/no-mount/localhost binding were reverified; only this synthetic container was stopped and its running state confirmed false. No container or volume was removed. TestClient bypasses application lifespan/seed hooks; provider calls are fake; report/index tests use temporary synthetic storage. Existing original .venv and frontend dependencies were reused. No application database, real report or original FAISS snapshot was read/modified.

Initial targeted PR19 run: **58 passed**, 0 failed/skipped, one existing Starlette/httpx warning, 69.34s. An earlier invocation from repository root failed collection (two ModuleNotFoundError: app); no tests ran then. Correcting the working directory resolved it. A resumed fail-fast run reported 42 passed and 1 failed (49.58s): a test used the common word "never" as a private-data sentinel, which also appeared in the standard limitations text. Replacing it with a unique sentinel corrected the assertion; no private field was exposed. The earlier interrupted regression terminal result could not be recovered and is not counted. Review also hardened numeric representability: extremely large JSON integers now produce validation/invalid-input responses instead of an uncaught overflow; this is not a clinical input limit. Final regression and affected results follow.

Frontend run once: `node --test frontend/tests/*.test.js` **11 passed**, 0 failed/skipped, 273.2068ms. `npm.cmd --prefix frontend run build` **passed**, 292 modules, 5.74s. Npm printed an available-update notice; nothing installed/upgraded. No browser/UI acceptance is claimed.

Backend command uses the original explicit Python path and, from PR19/backend, LIFORA_TEST_MONGO_URI=mongodb://127.0.0.1:27028, MONGO_URI matching that synthetic URI, MONGO_DB=lifora_pr19_unused, SEED_DEMO_DATA=false, HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1:

```text
python.exe -B -m pytest tests/test_ai_integration.py tests/test_research_models.py tests/test_report_retrieval.py tests/test_faiss_reliability.py tests/test_permissions.py tests/test_symptom_episodes.py tests/test_chronic_pain.py tests/test_monitoring_configurations.py tests/test_periodic_measurements.py tests/test_diagnosis_review.py tests/test_medications.py tests/test_health_alerts.py tests/test_emergency_rules.py tests/test_emergency_state.py -q --tb=short -p no:cacheprovider
```


Final evidence on 2026-12-21: **408 distinct backend tests passed**, with no remaining failures or skips. The full command above passed **403** tests in **324.81s**. The final affected command `python.exe -B -m pytest tests/test_ai_integration.py tests/test_research_models.py -q --tb=short -p no:cacheprovider` passed **72** in **57.99s**, including five newly added cases (three legacy explanation checks and two numeric-overflow checks); 67 overlap with the full run, so counts are not summed. The focused intermediate `tests/test_ai_integration.py -k legacy_` run passed 4, deselected 50, in 6.42s. Each final run emitted one existing Starlette/httpx deprecation warning; no dependency change was made. Temporary logs were captured outside the repository; no generated logs are included.

The final 72 tests include actual saved RF and CNN-LSTM loading/inference after the validated-bytes and overflow refinements; mocked failure cases are separate. Frontend results above are reused, not rerun. AST validation passed for all 10 changed/new Python files, the exact 16-file manifest was verified, no files are staged, and `git diff --check` passed (only Git's configured LF-to-CRLF notices). Both model artifacts still match tracked HEAD bytes. Original checkout status matches its preserved pre-existing changes; snapshots were not opened.

No unrelated hardware, training, browser or report-worker suite was rerun. Actual artifact inference is separate from mocked failure tests and is explicitly identified in test names and this inventory.

## Changed files

- New backend: `app/ai_api.py`, `app/ai_context.py`, `app/services/research_models.py`.
- Modified backend: `app/main.py`, `app/permissions.py`, `app/config.py`, `app/services/ml_service.py`, `app/services/rag_service.py`.
- New tests: `backend/tests/test_ai_integration.py`, `backend/tests/test_research_models.py`.
- Configuration: `.env.example` only; no actual environment file.
- Documentation: this handoff, PROJECT_PROGRESS.md, DEVELOPMENT_ROADMAP.md, TESTING_GUIDELINES.md, GITHUB_ACHIEVEMENTS.md.

## Remaining limitations and PR20 checklist

- [x] Owner handoff review and explicit finalization/publication approval received; merge requires separate approval.
- [ ] Review the title/README discrepancy without automatically editing the paper or architecture.
- [ ] Supply approved labelled evaluation data and a same-outcome threshold comparison protocol; no new accuracy/improvement claim yet.
- [ ] Validate target sensor placement/calibration/cadence and real acquisition contract before any operational model promotion.
- [ ] Provision/cache verified dependencies/artifacts; review resource budgets and process isolation. No hard inference-kill guarantee.
- [ ] Frontend integration/acceptance for bounded coverage, citations, verification and patient-switch clearing.
- [ ] Clinical review of generated interpretation; relevance and prompt-injection limits remain.
- [ ] Preserve all PR03/PR17/PR18 deployment and rollback restrictions.

Other limits: repeated source reads increase latency; source/application/provider authorization cannot be one cross-system transaction and revocation cannot recall already transmitted data; finite history/context bounds; current-state lists are not exhaustive entity search; source corrections can deliberately invalidate an in-flight response; historical PR15 overdue coverage remains bounded; PR18 evaluation is eventual; cached MiniLM weights are not revision-pinned; no new OCR or legacy conversion. PR20 is not implemented or started.
