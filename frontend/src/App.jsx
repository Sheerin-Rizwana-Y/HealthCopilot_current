import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { api, formatDate, beginProtectedScope } from './api.js';
import AppShell from './AppShell.jsx';
import { resolveDestination } from './navigation.js';
import AuthGate from './AuthGate.jsx';
import AdminUsers from './AdminUsers.jsx';
import ProfileCompletion from './ProfileCompletion.jsx';
import ProfilePage from './ProfilePage.jsx';
import DoctorDashboard from './DoctorDashboard.jsx';
import ReportsPanel from './ReportsPanel.jsx';
import PatientOverview, { ClinicalNotice } from './PatientOverview.jsx';
import CaregiverDashboard from './CaregiverDashboard.jsx';
import { ReportEvidence } from './ClinicalEvidence.jsx';
import { allowClinicalNavigation } from './clinicalCommands.js';
import HealthAlertsPanel from './HealthAlertsPanel.jsx';
import SymptomsRead from './SymptomsRead.jsx';
import { can, canOpenTab } from './permissions.js';

function Icon({ children }) {
  return <span className="icon" aria-hidden="true">{children}</span>;
}

function MetricCard({ label, value, unit, icon, tone = '' }) {
  return <article className={`metric-card ${tone}`}><div className="metric-top"><span>{label}</span><span className="metric-icon">{icon}</span></div><div className="metric-value">{value ?? '—'}<small>{value !== null && value !== undefined ? unit : ''}</small></div><div className="metric-foot">Latest recorded value</div></article>;
}

function Empty({ title, detail }) {
  return <div className="empty-state"><span className="empty-symbol">○</span><strong>{title}</strong><p>{detail}</p></div>;
}

const blankEmergencyContacts = () => [1, 2, 3].map((priority) => ({ name: '', relationship: priority === 1 ? 'primary caregiver' : 'caregiver', phone: '', priority }));

export default function App() {
  const [scope, setScope] = useState({ patient: '', generation: 0, blocked: [], noAuto: false, message: '' });
  function switchScope(patient, options = {}) {
    setScope((current) => ({
      patient, generation: current.generation + 1,
      blocked: options.reset ? [] : [...new Set([...current.blocked, ...(options.denied ? [options.denied] : [])])],
      noAuto: options.reset ? false : options.denied ? true : patient === '',
      message: options.message || '',
    }));
  }
  return <Session key={scope.generation} preferredPatient={scope.patient} blockedPatients={scope.blocked}
    noAuto={scope.noAuto} scopeMessage={scope.message} onSwitch={switchScope} />;
}

function Session({ preferredPatient, blockedPatients, noAuto, scopeMessage, onSwitch }) {
  const [token, setToken] = useState(() => localStorage.getItem('lifora_token') || '');
  const [user, setUser] = useState(null);
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginError, setLoginError] = useState('');
  const [loginNotice, setLoginNotice] = useState('');
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientId] = useState('');
  const [tab, setTab] = useState('overview');
  const [patientLoad, setPatientLoad] = useState('loading');
  const scopeRef = useRef(null);
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    const scope = token ? beginProtectedScope(token) : null;
    scopeRef.current = scope;
    return () => { mounted.current = false; scope?.dispose(); };
  }, [token]);
  function switchPatient(patient, options) {
    scopeRef.current?.dispose();
    onSwitch(patient, options);
  }
  function navigate(destination) {
    if (destination !== tab && !allowClinicalNavigation()) return;
    if (!canOpenTab(user?.role, destination)) { setNavigationError('This page is not available for your role.'); return; }
    setNavigationError('');
    setTab(destination);
    window.history.pushState({}, '', window.location.pathname + window.location.search + '#' + destination);
  }
  useEffect(() => {
    if (!user) return;
    function followLocation() {
      const requested = window.location.hash.slice(1);
      const next = resolveDestination(user.role, requested);
      if (next !== tab && !allowClinicalNavigation()) { window.history.replaceState({}, '', '#' + tab); return; }
      setNavigationError(requested && next !== requested ? 'This page is not available for your role.' : '');
      setTab(next);
    }
    window.addEventListener('hashchange', followLocation);
    window.addEventListener('popstate', followLocation);
    return () => { window.removeEventListener('hashchange', followLocation); window.removeEventListener('popstate', followLocation); };
  }, [user?.role, tab]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [navigationError, setNavigationError] = useState('');
  const [deniedPages, setDeniedPages] = useState([]);
  const [dashboard, setDashboard] = useState(null);
  const [vitals, setVitals] = useState([]);
  const [symptoms, setSymptoms] = useState([]);
  const [history, setHistory] = useState([]);
  const [medications, setMedications] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [system, setSystem] = useState(null);
  const [explanation, setExplanation] = useState(null);
  const [question, setQuestion] = useState('Which symptoms appear in the patient reports, and what does the trusted medical reference say about them?');
  const [vitalForm, setVitalForm] = useState({ heart_rate_bpm: '82', spo2_percent: '98', temperature_c: '36.8', fall_detected: false, medicine_box_open: false, movement_detected: true });
  const [symptomForm, setSymptomForm] = useState({ name: '', severity: 'mild', onset_at: new Date().toISOString().slice(0, 16), notes: '' });
  const [historyForm, setHistoryForm] = useState({ category: 'condition', name: '', details: '', reported_on: new Date().toISOString().slice(0, 10) });
  const [medicationForm, setMedicationForm] = useState({ name: '', dosage_text: 'Not recorded', schedule_text: 'Not recorded', notes: '' });
  const [emergencyData, setEmergencyData] = useState(null);
  const [emergencyLoad, setEmergencyLoad] = useState('loading');
  const [emergencyEvents, setEmergencyEvents] = useState([]);
  const [emergencyContacts, setEmergencyContacts] = useState([]);
  const [contactForm, setContactForm] = useState(blankEmergencyContacts);
  const [contactError, setContactError] = useState('');
  const [contactSaving, setContactSaving] = useState(false);
  const [audioEnabled, setAudioEnabled] = useState(false);
  const audioContextRef = useRef(null);
  const [resolveConfirmed, setResolveConfirmed] = useState({});
  const [resolutionNotes, setResolutionNotes] = useState({});

  const selectedPatient = useMemo(() => patients.find((p) => p.patient_id === patientId), [patients, patientId]);
  const allowed = (permission) => can(user?.role, permission);
  const activeEmergencyEvent = emergencyData?.active_events?.[0] || null;
  const activeAlarmKey = activeEmergencyEvent
    ? `${activeEmergencyEvent.event_id}:${activeEmergencyEvent.state}:${activeEmergencyEvent.local_alarm_state}:${activeEmergencyEvent.severity}`
    : '';

  const refreshPatientData = useCallback(async (id = patientId, authToken = token) => {
    if (!id || !authToken) return;
    setError('');
    const paths = [
      `/patients/${id}/dashboard`, `/patients/${id}/vitals?limit=30`, `/patients/${id}/symptoms`,
      `/patients/${id}/history`, `/patients/${id}/medications`, `/patients/${id}/alerts`,
    ];
    const [dash, vitalRows, symptomRows, historyRows, medRows, alertRows] = await Promise.all(
      paths.map((path) => api(path, { token: authToken })),
    );
    setDashboard(dash); setVitals(vitalRows); setSymptoms(symptomRows);
    setHistory(historyRows); setMedications(medRows); setAlerts(alertRows); setPatientLoad('ready');
  }, [patientId, token]);

  const refreshEmergencySnapshot = useCallback(async (id = patientId, authToken = token) => {
    if (!id || !authToken) return;
    const [snapshot, events] = await Promise.all([
      api(`/patients/${id}/emergency`, { token: authToken }),
      api(`/patients/${id}/emergency-events?limit=50`, { token: authToken }),
    ]);
    setEmergencyData(snapshot);
    setEmergencyEvents(events); setEmergencyLoad('ready');
  }, [patientId, token]);

  const loadEmergencyContacts = useCallback(async (id = patientId, authToken = token) => {
    if (!id || !authToken) return;
    try {
      const rows = await api(`/patients/${id}/emergency-contacts`, { token: authToken });
      setEmergencyContacts(rows);
      setContactForm([...rows.map((row) => ({ ...row })), ...blankEmergencyContacts()].slice(0, 3));
      setContactError('');
    } catch (e) {
      setEmergencyContacts([]);
      setContactForm(blankEmergencyContacts());
      setContactError(e.message);
    }
  }, [patientId, token]);

  useEffect(() => {
    if (!token || !patientId) return;
    let cancelled = false;
    async function pollEmergency() {
      try {
        const [snapshot, events] = await Promise.all([
          api(`/patients/${patientId}/emergency`, { token }),
          api(`/patients/${patientId}/emergency-events?limit=50`, { token }),
        ]);
        if (!cancelled) { setEmergencyData(snapshot); setEmergencyEvents(events); setEmergencyLoad('ready'); }
      } catch (e) {
        if (!cancelled) { setEmergencyLoad('error'); setContactError((current) => current || `Emergency status could not refresh: ${e.message}`); }
      }
    }
    pollEmergency();
    const timer = window.setInterval(pollEmergency, 5000);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [token, patientId]);

  useEffect(() => {
    if (token && patientId && tab === 'emergency') loadEmergencyContacts(patientId, token);
  }, [token, patientId, tab, loadEmergencyContacts]);

  useEffect(() => {
    const event = emergencyData?.active_events?.[0];
    const context = audioContextRef.current;
    if (!audioEnabled || !event || event.local_alarm_state !== 'active' || !context) return undefined;
    const critical = event.severity === 'critical';
    const beep = () => {
      if (context.state !== 'running') return;
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.type = 'square';
      oscillator.frequency.value = critical ? 880 : 560;
      gain.gain.setValueAtTime(0.001, context.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.12, context.currentTime + 0.025);
      gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.22);
      oscillator.connect(gain); gain.connect(context.destination);
      oscillator.start(); oscillator.stop(context.currentTime + 0.23);
    };
    beep();
    const timer = window.setInterval(beep, critical ? 950 : 1700);
    return () => window.clearInterval(timer);
  }, [audioEnabled, activeAlarmKey]);

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      if (!token) return;
      try {
        const [me, patientRows] = await Promise.all([api('/auth/me', { token }), api('/patients', { token })]);
        if (cancelled) return;
        if (!can(me.role, 'self')) { signOut(); return; }
        const authorizedPatients = patientRows.filter((p) => !blockedPatients.includes(p.patient_id));
        setUser(me); setPatients(authorizedPatients);
        setPatientId(can(me.role, 'medical') ? (authorizedPatients.some((p) => p.patient_id === preferredPatient) ? preferredPatient : noAuto ? '' : authorizedPatients[0]?.patient_id || '') : '');
        const requested = window.location.hash.slice(1);
        const destination = resolveDestination(me.role, requested);
        setTab(destination);
        if (requested && requested !== destination) setNavigationError('This page is not available for your role.');
      } catch (e) {
        if (!cancelled && e.name !== 'AbortError') signOut();
      }
    }
    bootstrap();
    return () => { cancelled = true; };
  }, [token]);

  useEffect(() => {
    if (!token || !patientId) return;
    let cancelled = false;
    setBusy(true);
    refreshPatientData(patientId, token).catch((e) => { if (!cancelled && e.name !== 'AbortError') { setError(e.message); setPatientLoad('error'); } }).finally(() => { if (!cancelled) setBusy(false); });
    return () => { cancelled = true; };
  }, [token, patientId, refreshPatientData]);

  async function handleLogin(username, password) {
    setLoginBusy(true); setLoginError(''); setLoginNotice(''); sessionStorage.removeItem('lifora_access_notice');
    try {
      const result = await api('/auth/login', { method: 'POST', body: { username, password } });
      if (!mounted.current) return;
      localStorage.setItem('lifora_token', result.access_token);
      setToken(result.access_token); setUser(result.user); setLoginError('');
    } catch (e) { setLoginError(e.message); }
    finally { setLoginBusy(false); }
  }

  function signOut() {
    scopeRef.current?.dispose();
    window.history.replaceState({}, '', window.location.pathname);
    onSwitch('', { reset: true });
    setLoginNotice('');
    localStorage.removeItem('lifora_token'); setToken(''); setUser(null); setPatients([]); setPatientId('');
    setDashboard(null); setExplanation(null); setTab('overview'); setNotice(''); setError(''); setEmergencyData(null); setEmergencyEvents([]); setEmergencyContacts([]); setAudioEnabled(false);
  }

  async function action(work, successMessage) {
    setBusy(true); setError(''); setNotice('');
    try { await work(); if (successMessage) setNotice(successMessage); if (patientId) await refreshPatientData(patientId, token); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  async function submitVital(event) {
    event.preventDefault();
    const body = {
      heart_rate_bpm: vitalForm.heart_rate_bpm === '' ? null : Number(vitalForm.heart_rate_bpm),
      spo2_percent: vitalForm.spo2_percent === '' ? null : Number(vitalForm.spo2_percent),
      temperature_c: vitalForm.temperature_c === '' ? null : Number(vitalForm.temperature_c),
      fall_detected: vitalForm.fall_detected,
      medicine_box_open: vitalForm.medicine_box_open,
      movement_detected: vitalForm.movement_detected,
      motion_event: vitalForm.movement_detected ? 'normal_motion' : 'still',
      signal_quality: 'good',
      source: 'caregiver_manual',
    };
    await action(() => api(`/patients/${patientId}/vitals`, { token, method: 'POST', body }), 'Reading saved. Rule alerts are evaluated separately from the LLM.');
  }

  async function submitSymptom(event) {
    event.preventDefault();
    const body = { ...symptomForm, onset_at: new Date(symptomForm.onset_at).toISOString() };
    await action(async () => { await api(`/patients/${patientId}/symptoms`, { token, method: 'POST', body }); setSymptomForm({ name: '', severity: 'mild', onset_at: new Date().toISOString().slice(0, 16), notes: '' }); }, 'Caregiver symptom saved as unverified.');
  }

  async function submitHistory(event) {
    event.preventDefault();
    await action(async () => { await api(`/patients/${patientId}/history`, { token, method: 'POST', body: historyForm }); setHistoryForm({ category: 'condition', name: '', details: '', reported_on: new Date().toISOString().slice(0, 10) }); }, 'History entry saved as unverified.');
  }

  async function submitMedication(event) {
    event.preventDefault();
    await action(async () => { await api(`/patients/${patientId}/medications`, { token, method: 'POST', body: medicationForm }); setMedicationForm({ name: '', dosage_text: 'Not recorded', schedule_text: 'Not recorded', notes: '' }); }, 'Medication record saved. This does not verify a prescription.');
  }

  async function submitExplanation(event) {
    event.preventDefault();
    setBusy(true); setError(''); setNotice(''); setExplanation(null);
    try {
      const result = await api(`/patients/${patientId}/explain`, { token, method: 'POST', body: { question, top_k: 3 } });
      setExplanation(result);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  async function acknowledge(alertId) {
    await action(() => api(`/patients/${patientId}/alerts/${alertId}/acknowledge`, { token, method: 'POST' }), 'Alert acknowledged.');
  }

  async function recordMedicationEvent(medicationId, eventName) {
    await action(() => api(`/patients/${patientId}/medications/${medicationId}/events`, { token, method: 'POST', body: { event: eventName, notes: 'Recorded from caregiver dashboard.' } }), 'Medication event recorded.');
  }

  async function loadSystemStatus() {
    setBusy(true); setError('');
    try { setSystem(await api('/system/status', { token })); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  function enableBrowserAlarm() {
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) { setError('This browser does not support browser audio alerts. The hardware buzzer adapter is separate.'); return; }
      if (!audioContextRef.current) audioContextRef.current = new AudioContextClass();
      audioContextRef.current.resume();
      setAudioEnabled(true);
      setNotice('Browser alarm enabled for this open dashboard session. Keep the page open; this is not a substitute for the device buzzer.');
    } catch (e) { setError(`Could not enable browser sound: ${e.message}`); }
  }

  async function saveEmergencyContacts(event) {
    event.preventDefault();
    const filled = contactForm.filter((row) => row.name.trim() || row.phone.trim());
    if (filled.some((row) => !row.name.trim() || !row.phone.trim())) {
      setContactError('For each contact row you use, enter both a name and a phone number.');
      return;
    }
    const contacts = filled.map((row, index) => ({
      name: row.name.trim(), relationship: row.relationship.trim() || 'caregiver',
      phone: row.phone.trim(), priority: index + 1,
    }));
    setContactSaving(true); setContactError(''); setError(''); setNotice('');
    try {
      const result = await api(`/patients/${patientId}/emergency-contacts`, { token, method: 'PUT', body: { contacts } });
      setNotice(`Saved ${result.contact_count} emergency contact(s). Phone numbers are encrypted in MongoDB.`);
      await loadEmergencyContacts(patientId, token);
      await refreshEmergencySnapshot(patientId, token);
    } catch (e) { setContactError(e.message); }
    finally { setContactSaving(false); }
  }

  async function emergencyEventAction(eventId, actionName) {
    setBusy(true); setError(''); setNotice('');
    try {
      if (actionName === 'respond') {
        await api(`/patients/${patientId}/emergency-events/${eventId}/respond`, { token, method: 'POST', body: { person_is_responsive: true } });
        setNotice('Responsiveness recorded. The event remains unresolved and monitoring continues.');
      } else if (actionName === 'acknowledge') {
        await api(`/patients/${patientId}/emergency-events/${eventId}/acknowledge`, { token, method: 'POST' });
        setNotice('Alert acknowledged. This does not resolve the event; monitoring continues.');
      } else if (actionName === 'resolve') {
        const notes = (resolutionNotes[eventId] || '').trim();
        if (!resolveConfirmed[eventId]) throw new Error('Tick the safety-confirmation checkbox after physically verifying the person.');
        if (notes.length < 3) throw new Error('Add a short resolution note before resolving the event.');
        await api(`/patients/${patientId}/emergency-events/${eventId}/resolve`, { token, method: 'POST', body: { safety_confirmed: true, notes } });
        setNotice('Event marked resolved after caregiver confirmation.');
        setResolveConfirmed((current) => ({ ...current, [eventId]: false }));
      }
      await refreshEmergencySnapshot(patientId, token);
      await refreshPatientData(patientId, token);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  useEffect(() => { if (token && tab === 'system' && can(user?.role, 'system')) loadSystemStatus(); }, [token, tab, user?.role]);
  useEffect(() => {
    const revoke = (event) => {
      if (event.detail.token === token) {
        sessionStorage.setItem('lifora_access_notice', 'Your session expired or access changed. Please sign in again.');
        signOut();
      }
    };
    const accountChanged = (event) => {
      if (event.key === 'lifora_token' && event.newValue !== token) { window.history.replaceState({}, '', window.location.pathname); switchPatient('', { reset: true }); }
    };
    const denied = (event) => {
      if (event.detail.token !== token) return;
      if (event.detail.patientId) {
        switchPatient('', { denied: event.detail.patientId, message: 'Access to that patient is no longer available. Choose another authorized patient or open your profile.' });
      } else {
        // Clear only the denied non-patient destination; retain unrelated patient data/session.
        const page = event.detail.path.startsWith('/profile') ? 'security' : event.detail.path.startsWith('/admin/') ? 'users' : event.detail.path.startsWith('/system/') ? 'system' : null;
        if (page) setDeniedPages((pages) => [...new Set([...pages, page])]);
        if (page === 'system') setSystem(null);
        setNavigationError('Access to the requested information was denied. Your other authorized pages remain available.');
      }
    };
    window.addEventListener('lifora-scope-denied', denied);
    window.addEventListener('lifora-access-denied', revoke);
    window.addEventListener('storage', accountChanged);
    return () => {
      window.removeEventListener('lifora-access-denied', revoke);
      window.removeEventListener('lifora-scope-denied', denied);
      window.removeEventListener('storage', accountChanged);
    };
  }, [token]);


  if (!token) return <AuthGate
    onLogin={handleLogin}
    onAuthenticated={(result) => {
      if (!mounted.current) return;
      localStorage.setItem('lifora_token', result.access_token);
      setToken(result.access_token);
      setUser(result.user);
      setLoginError('');
    }}
    busy={loginBusy}
    error={loginError}
    notice={loginNotice || sessionStorage.getItem('lifora_access_notice') || ''}
  />;

  if (!user) return <p role="status">Loading account permissions...</p>;

  const latest = dashboard?.latest_vitals;
  const openAlerts = alerts.filter((item) => !item.acknowledged);

  return (
    <AppShell user={user} tab={tab} onNavigate={navigate} patients={patients} patientId={patientId} onPatientChange={switchPatient} onLogout={signOut}>
        {['patient', 'caregiver', 'family_member', 'doctor'].includes(user.role) && <ClinicalNotice key={`${token}:${patientId}`} token={token} tab={tab} />}
        {navigationError && <p className="scope-status" role="alert">{navigationError}</p>}
        {deniedPages.includes(tab) && <p className="scope-status" role="alert">This page is unavailable because access was denied.</p>}
        {scopeMessage && <p className="scope-status" role="status">{scopeMessage}</p>}
        {can(user.role, 'medical') && !patientId && <p className="scope-status" role="status">No patient selected. Choose an authorized patient when available. Your profile remains accessible.</p>}
        {patientId && ['overview', 'symptoms', 'history'].includes(tab) && patientLoad !== 'ready' && <p className="scope-status" role="status">{patientLoad === 'error' ? 'Patient information is unavailable. No empty or normal state is inferred.' : 'Loading authorized patient information...'}</p>}
        {activeEmergencyEvent && activeEmergencyEvent.local_alarm_state === 'active' && <div className={`emergency-global-banner ${activeEmergencyEvent.severity === 'critical' ? 'critical' : 'warning'}`} role="alert"><div><strong>{activeEmergencyEvent.severity === 'critical' ? 'CRITICAL EMERGENCY ALERT' : 'HEALTH WARNING'}</strong><span>{activeEmergencyEvent.event_type.replaceAll('_', ' ')} · {activeEmergencyEvent.reasons?.[0] || 'Review the active event.'}</span></div><button className="secondary small-button" onClick={() => navigate('emergency')}>Review alert</button>{!audioEnabled && <button className="primary small-button" onClick={enableBrowserAlarm}>Enable sound</button>}</div>}
        {error && <div className="banner error-banner"><Icon>!</Icon><span>{error}</span><button onClick={() => setError('')}>×</button></div>}
        {notice && <div className="banner success-banner"><Icon>✓</Icon><span>{notice}</span><button onClick={() => setNotice('')}>×</button></div>}
        {!canOpenTab(user?.role, tab) && <p role="alert">Access denied. Choose an authorized page.</p>}
        {busy && <div className="loading-line"><span /></div>}

        {!deniedPages.includes('security') && tab !== 'security' && <ProfileCompletion token={token} onOpen={() => navigate('security')} />}
        {patientId && patientLoad === 'ready' && user?.role === 'patient' && tab === 'overview' && <PatientOverview key={patientId} patientId={patientId} token={token} patient={selectedPatient} latest={latest} rows={vitals} user={user} history={history} medications={medications} onNavigate={navigate} onProfile={() => navigate('security')} />}
        {patientId && patientLoad === 'ready' && user?.role === 'family_member' && canOpenTab(user.role, tab) && ['overview', 'symptoms', 'history', 'ai'].includes(tab) && <PatientOverview key={`${token}:${patientId}`} initialSection={({ symptoms: 'symptoms', history: 'records', ai: 'ai' })[tab] || 'readings'} patientId={patientId} token={token} patient={selectedPatient} latest={latest} rows={vitals} user={user} history={history} medications={medications} onNavigate={navigate} onProfile={() => navigate('security')} />}
        {patientId && patientLoad === 'ready' && user?.role === 'doctor' && canOpenTab(user.role, tab) && ['overview', 'symptoms', 'history', 'ai'].includes(tab) && <DoctorDashboard patients={patients} onSelect={switchPatient} key={`${token}:${patientId}`} initialSection={({ symptoms: 'symptoms', history: 'records', ai: 'ai' })[tab] || 'readings'} patientId={patientId} token={token} patient={selectedPatient} latest={latest} rows={vitals} user={user} history={history} medications={medications} onNavigate={navigate} onProfile={() => navigate('security')} />}
        {patientId && patientLoad === 'ready' && user?.role === 'caregiver' && canOpenTab(user.role, tab) && ['overview', 'symptoms', 'history', 'ai'].includes(tab) && <CaregiverDashboard key={`${token}:${patientId}`} initialSection={({ symptoms: 'symptoms', history: 'records', ai: 'ai' })[tab] || 'readings'} patientId={patientId} token={token} patient={selectedPatient} latest={latest} rows={vitals} user={user} history={history} medications={medications} onNavigate={navigate} onProfile={() => navigate('security')} />}

        {user?.role !== 'doctor' && user?.role !== 'patient' && user?.role !== 'family_member' && patientId && patientLoad === 'ready' && canOpenTab(user?.role, 'overview') && tab === 'overview' && <>
          {user?.role !== 'caregiver' && <>
          <section className="welcome-row"><div><h2>{selectedPatient?.display_name || 'Patient overview'}</h2><p>Current status and recent observations <span className="subtle-separator">/</span> <span className="muted">{selectedPatient?.synthetic ? 'Synthetic demo profile' : 'Caregiver-managed profile'}</span></p></div><div className="updated-label">Updated {formatDate(latest?.recorded_at)}</div></section>
          <section className="metric-grid">
            <MetricCard label="Heart rate" value={latest?.heart_rate_bpm} unit=" bpm" icon="♡" />
            <MetricCard label="Blood oxygen" value={latest?.spo2_percent} unit="%" icon="◉" tone="teal" />
            <MetricCard label="Temperature" value={latest?.temperature_c} unit=" °C" icon="⌁" tone="sand" />
            <MetricCard label="Open alerts" value={dashboard?.unacknowledged_alert_count} unit="" icon="!" tone={openAlerts.length ? 'rose' : ''} />
          </section>
          </>}
          <section className="two-column">
            {allowed('reading') && <div className="panel"><div className="panel-heading"><div><p className="eyebrow">DEVICE / CAREGIVER INPUT</p><h3>Add a reading</h3></div><span className="panel-icon">⌁</span></div><p className="panel-description">Manual test input. The ESP32 can post to the protected device-ingest endpoint.</p>
              <form className="form-grid" onSubmit={submitVital}>
                <label>Heart rate (bpm)<input type="number" min="20" max="250" value={vitalForm.heart_rate_bpm} onChange={(e) => setVitalForm({ ...vitalForm, heart_rate_bpm: e.target.value })} /></label>
                <label>SpO₂ (%)<input type="number" min="50" max="100" step="0.1" value={vitalForm.spo2_percent} onChange={(e) => setVitalForm({ ...vitalForm, spo2_percent: e.target.value })} /></label>
                <label>Temperature (°C)<input type="number" min="25" max="45" step="0.1" value={vitalForm.temperature_c} onChange={(e) => setVitalForm({ ...vitalForm, temperature_c: e.target.value })} /></label>
                <div className="check-stack"><label className="check-label"><input type="checkbox" checked={vitalForm.fall_detected} onChange={(e) => setVitalForm({ ...vitalForm, fall_detected: e.target.checked })} /> Existing fall-model event (test)</label><label className="check-label"><input type="checkbox" checked={vitalForm.movement_detected} onChange={(e) => setVitalForm({ ...vitalForm, movement_detected: e.target.checked })} /> Movement detected</label><label className="check-label"><input type="checkbox" checked={vitalForm.medicine_box_open} onChange={(e) => setVitalForm({ ...vitalForm, medicine_box_open: e.target.checked })} /> Medicine box opened</label></div>
                <button className="primary" disabled={busy}>Save reading <span>→</span></button>
              </form><p className="micro-note">Rule thresholds are illustrative prototype settings, not clinically validated alarms.</p>
            </div>}
            <div className="panel alerts-panel"><div className="panel-heading"><div><p className="eyebrow">INDEPENDENT RULE ENGINE</p><h3>Alerts to review <span className="count-bubble">{openAlerts.length}</span></h3></div><span className="panel-icon alert-icon">!</span></div><p className="panel-description">Alerts do not depend on the LLM and cannot be dismissed by an AI explanation.</p>
              {openAlerts.length === 0 ? <Empty title="No open prototype alerts" detail="Device and manual readings are checked against the current demo rules." /> : <div className="alert-list">{openAlerts.slice(0, 5).map((item) => <div className="alert-row" key={item.id}><div className={`severity-mark ${item.severity}`}>!</div><div className="alert-copy"><strong>{item.title}</strong><p>{item.message}</p><small>{formatDate(item.created_at)}</small></div>{allowed('alertAcknowledge') && <button className="icon-button" title="Acknowledge" onClick={() => acknowledge(item.id)}>✓</button>}</div>)}</div>}
            </div>
          </section>

        </>}

        {user?.role !== 'doctor' && user?.role !== 'patient' && user?.role !== 'family_member' && user?.role !== 'caregiver' && patientId && patientLoad === 'ready' && canOpenTab(user?.role, 'overview') && tab === 'overview' && <>
          <section className="panel explanation-panel"><div className="panel-heading"><div><p className="eyebrow">RAG + LLM</p><h3>Evidence-linked explanation</h3></div><span className="mode-tag">Optional cloud model</span></div><p className="panel-description">Local retrieval finds patient-report passages and a separate trusted-reference index. The cloud LLM is disabled by default; enable it only for the approved synthetic demo until privacy review is complete.</p><form className="explain-form" onSubmit={submitExplanation}><textarea rows="2" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={500} /><button className="primary" disabled={busy}>Generate explanation <span>→</span></button></form>
            {explanation && <div className="explanation-result"><div className="result-top"><span className="result-check">✓</span><div><strong>Explanation generated</strong><small>{explanation.mode?.replaceAll('_', ' ')} · {explanation.model} · {explanation.latency_seconds}s</small></div></div><div className="answer-markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{explanation.answer || ""}</ReactMarkdown></div><p className="micro-note">{explanation.validation} This is not a diagnosis.</p><details><summary>View evidence packet and citations</summary><pre>{JSON.stringify(explanation.sources, null, 2)}</pre></details></div>}
          </section>
        </>}

        {patientId && tab === 'emergency' && emergencyLoad !== 'ready' && <p className="scope-status" role="status">{emergencyLoad === 'error' ? 'Emergency information is unavailable. Safety cannot be inferred.' : 'Loading authorized emergency information...'}</p>}
        {patientId && emergencyLoad === 'ready' && canOpenTab(user?.role, 'emergency') && tab === 'emergency' && <>
          <section className="emergency-summary-grid">
            <div className={`panel emergency-status-card status-${emergencyData?.monitoring_status || 'loading'}`}>
              <div className="panel-heading"><div><p className="eyebrow">CONTINUOUS MONITORING</p><h3>Emergency status</h3></div><span className={`emergency-status-pill ${activeEmergencyEvent?.severity || emergencyData?.monitoring_status || 'unknown'}`}>{(emergencyData?.monitoring_status || 'loading').replaceAll('_', ' ')}</span></div>
              {activeEmergencyEvent ? <><p className="emergency-event-title">{activeEmergencyEvent.event_type.replaceAll('_', ' ')}</p><p className="panel-description">{activeEmergencyEvent.reasons?.join(' · ') || 'An unresolved event needs review.'}</p><div className="emergency-meta"><span>Started {formatDate(activeEmergencyEvent.created_at)}</span><span>Local alarm: {activeEmergencyEvent.local_alarm_state || 'silent'}</span><span>Notifications: {(activeEmergencyEvent.notification_status || 'unknown').replaceAll('_', ' ')}</span></div></> : <p className="panel-description">{emergencyData?.monitoring_status === 'normal_verified' ? 'Current readings and movement are within configured prototype ranges.' : 'Safety cannot be marked normal until sensor readings and movement evidence are sufficient.'}</p>}
              <div className="emergency-actions"><button className="primary" onClick={enableBrowserAlarm}>Enable browser sound</button><button className="secondary" onClick={() => refreshEmergencySnapshot().catch((e) => setError(e.message))}>Refresh status ↻</button></div>
              <p className="micro-note">Browser audio works only while this page is open and sound is enabled. The ESP32 buzzer/LED must be connected by its firmware using the device alert-state endpoint.</p>
            </div>
            <div className="panel"><div className="panel-heading"><div><p className="eyebrow">MONITORING POLICY</p><h3>Active configuration</h3></div></div>
              {emergencyData?.configuration ? <div className="policy-list"><div><span>Inactivity threshold</span><strong>{emergencyData.configuration.inactivity_threshold_seconds}s</strong></div><div><span>Sensor data stale timeout</span><strong>{emergencyData.configuration.sensor_stale_after_seconds}s</strong></div><div><span>Vital trend window</span><strong>{emergencyData.configuration.trend_window_seconds}s</strong></div><div><span>Check-in response timeout</span><strong>{emergencyData.configuration.inactivity_response_timeout_seconds}s</strong></div><div><span>Critical alarm / local snooze</span><strong>{emergencyData.configuration.local_alarm_active_seconds}s / {emergencyData.configuration.local_alarm_snooze_seconds}s</strong></div><div><span>Persistent vital threshold</span><strong>{emergencyData.configuration.vital_persistence_seconds}s</strong></div><div><span>Twilio SMS / calls</span><strong>{emergencyData.configuration.sms_enabled ? 'SMS on' : 'SMS off'} · {emergencyData.configuration.calls_enabled ? 'calls on' : 'calls off'}</strong></div><div><span>Twilio credentials</span><strong>{emergencyData.configuration.twilio_credentials_configured ? 'configured' : 'missing'}</strong></div><div><span>Contact encryption key</span><strong>{emergencyData.configuration.contact_encryption_configured ? 'configured' : 'not configured'}</strong></div></div> : <Empty title="Waiting for monitoring status" detail="Status refreshes automatically every five seconds." />}
            </div>
          </section>

          <section className="page-grid emergency-page-grid">
            <div className="panel"><div className="panel-heading"><div><p className="eyebrow">CONTACT CONFIGURATION</p><h3>Emergency contacts</h3></div></div>
              <p className="panel-description">Use E.164 format, including the plus sign and country code. Phone numbers are encrypted in MongoDB; configure the encryption key before saving. Twilio delivery is disabled by default.</p>
              {contactError && <div className="inline-error">{contactError}</div>}
              {allowed('contacts') ? (              <form className="stack" onSubmit={saveEmergencyContacts}>
                {contactForm.map((contact, index) => <div className="contact-editor" key={contact.contact_id || `contact-${index}`}><div className="contact-editor-title"><strong>{index === 0 ? 'Primary contact' : `Secondary contact ${index + 1}`}</strong><span>Priority {index + 1}</span></div><label>Name<input value={contact.name || ''} onChange={(e) => setContactForm((rows) => rows.map((row, i) => i === index ? { ...row, name: e.target.value } : row))} maxLength={100} placeholder="Caregiver name" /></label><label>Relationship<input value={contact.relationship || ''} onChange={(e) => setContactForm((rows) => rows.map((row, i) => i === index ? { ...row, relationship: e.target.value } : row))} maxLength={50} placeholder="e.g. family caregiver" /></label><label>Phone number<input type="tel" value={contact.phone || ''} onChange={(e) => setContactForm((rows) => rows.map((row, i) => i === index ? { ...row, phone: e.target.value } : row))} maxLength={16} placeholder="+countrycode and number" /></label></div>)}
                <button className="primary" disabled={contactSaving || busy}>{contactSaving ? 'Saving contacts…' : 'Save encrypted contacts'} <span>→</span></button>
              </form>) : <div><p>Emergency contacts are read-only for your role.</p>{emergencyContacts.map((contact) => <p key={contact.contact_id}>{contact.name} &middot; {contact.relationship} &middot; {contact.phone}</p>)}</div>}
              <p className="micro-note">Do not enter real numbers for a demo unless you have consent and intentionally configured a verified Twilio test workflow. Numbers are never written to application logs.</p>
            </div>
            <div className="panel"><div className="panel-heading"><div><p className="eyebrow">UNRESOLVED EVENTS</p><h3>Emergency queue <span className="count-bubble">{emergencyData?.active_events?.length || 0}</span></h3></div></div>
              {!emergencyData ? <Empty title="Loading emergency state" detail="The API status is being retrieved." /> : (emergencyData.active_events || []).length === 0 ? <Empty title="No unresolved emergency events" detail={emergencyData.monitoring_status === 'normal_verified' ? 'Latest available readings are verified within the configured prototype ranges.' : 'No active event is recorded, but missing movement or vital data is not considered proof of safety.'} /> : <div className="emergency-event-list">{emergencyData.active_events.map((event) => <article className={`emergency-event-card ${event.severity}`} key={event.event_id}><div className="emergency-event-head"><div><strong>{event.event_type.replaceAll('_', ' ')}</strong><small>{formatDate(event.created_at)} · {event.state.replaceAll('_', ' ')}</small></div><span className={`emergency-status-pill ${event.severity}`}>{event.severity}</span></div><ul>{(event.reasons || []).map((reason, i) => <li key={`${event.event_id}-reason-${i}`}>{reason}</li>)}</ul><p className="micro-note">Acknowledgment does not resolve this event. Verify the person's safety before resolving.</p><div className="event-action-row">{allowed('respond') && (event.severity === 'warning' || event.event_type.includes('inactivity')) && !event.person_responded && <button className="secondary small-button" disabled={busy} onClick={() => emergencyEventAction(event.event_id, 'respond')}>Record person check-in</button>}{allowed('acknowledge') && !event.acknowledged && <button className="secondary small-button" disabled={busy} onClick={() => emergencyEventAction(event.event_id, 'acknowledge')}>Caregiver acknowledge</button>}</div>{allowed('resolve') && <div className="resolve-controls"><label className="check-label"><input type="checkbox" checked={!!resolveConfirmed[event.event_id]} onChange={(e) => setResolveConfirmed((current) => ({ ...current, [event.event_id]: e.target.checked }))} /> I have physically verified the person's safety</label><label>Resolution note<textarea rows="2" value={resolutionNotes[event.event_id] || ''} onChange={(e) => setResolutionNotes((current) => ({ ...current, [event.event_id]: e.target.value }))} maxLength={300} placeholder="Describe the safety check performed" /></label><button className="primary small-button" disabled={busy || !resolveConfirmed[event.event_id] || (resolutionNotes[event.event_id] || '').trim().length < 3} onClick={() => emergencyEventAction(event.event_id, 'resolve')}>Resolve after verification</button></div>}<details><summary>Event timeline</summary><div className="timeline-list">{(event.timeline || []).map((item, i) => <div className="timeline-item" key={`${event.event_id}-timeline-${i}`}><span className="timeline-dot" /><div><strong>{item.kind?.replaceAll('_', ' ')}</strong><p>{item.note}</p><small>{formatDate(item.at)}</small></div></div>)}</div></details></article>)}</div>}
            </div>
          </section>
          <section className="panel system-panel"><div className="panel-heading"><div><p className="eyebrow">AUDIT HISTORY</p><h3>Recent emergency events</h3></div></div>{emergencyEvents.filter((event) => event.status === 'resolved').length === 0 ? <Empty title="No resolved events yet" detail="Resolved emergency events and their audit trails will appear here." /> : <div className="emergency-event-list">{emergencyEvents.filter((event) => event.status === 'resolved').slice(0, 10).map((event) => <article className="history-item" key={event.event_id}><div className="history-symbol">✓</div><div className="history-copy"><strong>{event.event_type.replaceAll('_', ' ')}</strong><span>Resolved · {formatDate(event.resolved_at)}</span><p>{event.resolution_note || 'No resolution note recorded.'}</p></div></article>)}</div>}</section>
        </>}

        {patientId && user?.role === 'patient' && tab === 'symptoms' && <SymptomsRead key={patientId} patientId={patientId} token={token} />}

        {user?.role !== 'doctor' && user?.role !== 'patient' && user?.role !== 'family_member' && user?.role !== 'caregiver' && patientId && patientLoad === 'ready' && canOpenTab(user?.role, 'symptoms') && tab === 'symptoms' && <section className="page-grid">{allowed('symptom') && <div className="panel"><div className="panel-heading"><div><p className="eyebrow">CAREGIVER OBSERVATION</p><h3>Record a symptom</h3></div></div><form className="stack" onSubmit={submitSymptom}><label>Symptom<input value={symptomForm.name} onChange={(e) => setSymptomForm({ ...symptomForm, name: e.target.value })} required maxLength={100} placeholder="e.g. dizziness" /></label><label>Severity<select value={symptomForm.severity} onChange={(e) => setSymptomForm({ ...symptomForm, severity: e.target.value })}><option value="mild">Mild</option><option value="moderate">Moderate</option><option value="severe">Severe</option></select></label><label>Onset date and time<input type="datetime-local" value={symptomForm.onset_at} onChange={(e) => setSymptomForm({ ...symptomForm, onset_at: e.target.value })} required /></label><label>Notes<textarea rows="3" value={symptomForm.notes} onChange={(e) => setSymptomForm({ ...symptomForm, notes: e.target.value })} maxLength={500} placeholder="Optional context, not a diagnosis" /></label><button className="primary" disabled={busy}>Save symptom <span>→</span></button></form><p className="micro-note">Every entry is marked reported and unverified.</p></div>}<div className="panel"><div className="panel-heading"><div><p className="eyebrow">RECENT RECORDS</p><h3>Symptom timeline <span className="count-bubble">{symptoms.length}</span></h3></div></div>{symptoms.length === 0 ? <Empty title="No symptoms recorded" detail="Add a caregiver observation to start the timeline." /> : <div className="timeline-list">{symptoms.map((item) => <article className="timeline-item" key={item.id}><span className={`timeline-dot ${item.severity}`} /><div><div className="timeline-title"><strong>{item.name}</strong><span className={`severity-pill ${item.severity}`}>{item.severity}</span></div><p>{item.notes || 'No additional notes.'}</p><small>{formatDate(item.onset_at)} · {item.verification_status || 'unverified'}</small></div></article>)}</div>}</div></section>}

        {canOpenTab(user?.role, 'reports') && tab === 'reports' && <ReportsPanel key={`${patientId}:${token}`} patientId={patientId} token={token} user={user} />}
        {['patient', 'caregiver', 'family_member', 'doctor'].includes(user?.role) && patientId && patientLoad === 'ready' && canOpenTab(user.role, 'reports') && tab === 'reports' && <ReportEvidence key={patientId} patientId={patientId} token={token} />}
        {user?.role === 'patient' && patientId && tab === 'emergency' && <HealthAlertsPanel key={patientId} patientId={patientId} token={token} />}

        {user?.role === 'patient' && patientId && patientLoad === 'ready' && tab === 'history' && <PatientOverview key={patientId + ':history'} patientId={patientId} token={token} patient={selectedPatient} latest={latest} rows={vitals} user={user} history={history} medications={medications} onNavigate={navigate} initialSection="records" onProfile={() => navigate('security')} />}

        {user?.role !== 'doctor' && user?.role !== 'patient' && user?.role !== 'family_member' && user?.role !== 'caregiver' && patientId && patientLoad === 'ready' && canOpenTab(user?.role, 'history') && tab === 'history' && <section className="page-grid">{allowed('history') && <div className="panel"><div className="panel-heading"><div><p className="eyebrow">STRUCTURED PATIENT CONTEXT</p><h3>Add history entry</h3></div></div><form className="stack" onSubmit={submitHistory}><label>Category<select value={historyForm.category} onChange={(e) => setHistoryForm({ ...historyForm, category: e.target.value })}><option value="condition">Condition (reported)</option>{allowed('diagnosis') && <option value="diagnosis">Diagnosis (reported)</option>}<option value="medication">Medication</option><option value="allergy">Allergy</option><option value="other">Other</option></select></label><label>Name<input value={historyForm.name} onChange={(e) => setHistoryForm({ ...historyForm, name: e.target.value })} required maxLength={120} /></label><label>Reported on<input type="date" value={historyForm.reported_on} onChange={(e) => setHistoryForm({ ...historyForm, reported_on: e.target.value })} required /></label><label>Details<textarea rows="3" value={historyForm.details} onChange={(e) => setHistoryForm({ ...historyForm, details: e.target.value })} maxLength={500} /></label><button className="primary" disabled={busy}>Save history <span>→</span></button></form></div>}<div className="panel"><div className="panel-heading"><div><p className="eyebrow">UNVERIFIED ENTRIES</p><h3>Medical history <span className="count-bubble">{history.length}</span></h3></div></div>{history.length === 0 ? <Empty title="No history entries" detail="Reported history is kept separate from report evidence." /> : <div className="history-list">{history.map((item) => <article className="history-item" key={item.id}><div className="history-symbol">{item.category === 'medication' ? '＋' : item.category === 'allergy' ? '◇' : '○'}</div><div className="history-copy"><strong>{item.name}</strong><span>{item.category} · {item.verification_status || 'unverified'}</span><p>{item.details || 'No details recorded.'}</p><small>Reported on {String(item.reported_on || '').slice(0, 10)}</small></div></article>)}</div>}</div><div className="panel medication-panel"><div className="panel-heading"><div><p className="eyebrow">MEDICATION RECORDS</p><h3>{allowed('medication') ? 'Add medication record' : 'Medication records'}</h3></div></div>{allowed('medication') && <form className="form-grid" onSubmit={submitMedication}><label>Name<input value={medicationForm.name} onChange={(e) => setMedicationForm({ ...medicationForm, name: e.target.value })} required /></label><label>Dosage text<input value={medicationForm.dosage_text} onChange={(e) => setMedicationForm({ ...medicationForm, dosage_text: e.target.value })} /></label><label>Schedule text<input value={medicationForm.schedule_text} onChange={(e) => setMedicationForm({ ...medicationForm, schedule_text: e.target.value })} /></label><label>Notes<input value={medicationForm.notes} onChange={(e) => setMedicationForm({ ...medicationForm, notes: e.target.value })} /></label><button className="primary" disabled={busy}>Save medication <span>→</span></button></form>}<p className="micro-note">Reported medication records remain unverified. Only caregivers can record adherence.</p><div className="medication-list">{medications.map((med) => <article className="medication-row" key={med.id}><div><strong>{med.name}</strong><p>{med.dosage_text} · {med.schedule_text}</p><small>{med.verification_status || 'unverified'}</small></div>{allowed('adherence') && <div className="medication-actions"><button className="secondary small-button" onClick={() => recordMedicationEvent(med.id, 'dose_marked_taken')}>Mark taken</button></div>}</article>)}</div></div></section>}

        {!deniedPages.includes('users') && canOpenTab(user?.role, 'users') && tab === 'users' && user?.role === 'admin' && <AdminUsers token={token} patients={patients} />}

        {!deniedPages.includes('security') && canOpenTab(user?.role, 'security') && tab === 'security' && <ProfilePage token={token} onUpdated={(profile) => setUser((current) => ({ ...current, full_name: profile.full_name }))} onPasswordChanged={(message) => { sessionStorage.setItem('lifora_access_notice', message); signOut(); }} />}

        {!deniedPages.includes('system') && canOpenTab(user?.role, 'system') && tab === 'system' && <section className="panel system-panel"><div className="panel-heading"><div><p className="eyebrow">CONFIGURATION / HEALTH CHECK</p><h3>Service status</h3></div><button className="secondary" onClick={loadSystemStatus}>Refresh status ↻</button></div>{!system ? <Empty title="Status not loaded" detail="The system status is fetched from the authenticated API." /> : <div className="system-grid"><div className="system-card"><h4>RAG + LLM</h4><p>Cloud LLM: <b>{system.rag.cloud_llm_enabled ? 'enabled' : 'disabled'}</b></p><p>Groq key configured: <b>{system.rag.groq_key_configured ? 'yes' : 'no'}</b></p><p>Trusted reference index: <b>{system.rag.trusted_reference_index_pointer_exists ? 'present' : 'not built'}</b></p><pre>{JSON.stringify(system.rag.scripts, null, 2)}</pre></div><div className="system-card"><h4>Database & privacy</h4><p>MongoDB: <b>{system.database}</b></p><p>Real PDF uploads: <b>{system.privacy.real_report_uploads_enabled ? 'enabled' : 'synthetic-only'}</b></p><p>Real data to cloud: <b>{system.privacy.real_data_to_cloud_llm_enabled ? 'enabled' : 'blocked'}</b></p><p className="micro-note">{system.privacy.note}</p></div><div className="system-card"><h4>ML integration</h4><pre>{JSON.stringify(system.ml, null, 2)}</pre></div><div className="system-card"><h4>Emergency monitoring</h4><pre>{JSON.stringify(system.emergency_monitoring, null, 2)}</pre></div></div>}</section>}

        <footer className="app-footer"><span>© Lifora prototype</span><span>Patient facts · caregiver observations · trusted references remain distinct</span><span>Not for clinical use</span></footer>
    </AppShell>
  );
}
