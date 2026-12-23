import { useMemo, useRef, useState } from 'react';
import { authFieldErrors, localPhoneErrorField, clearEditedField } from './authErrors.js';
import PasswordField from './PasswordField.jsx';
import './auth.css';
import { api } from './api.js';
import { validPhone, validateRegistration } from './registrationValidation.js';

const CONTACT_ROLES = [
  { role: 'caregiver', label: 'Caregiver' },
  { role: 'family_member', label: 'Family member' },
  { role: 'doctor', label: 'Doctor' },
];

const emptyContacts = () => CONTACT_ROLES.map((item) => ({
  role: item.role, full_name: '', email: '', phone: '', relationship: '',
}));

function authMessage(message) {
  return /failed to fetch|networkerror|load failed/i.test(message)
    ? 'Unable to reach the Lifora service. Check your connection and try again.'
    : message;
}

export default function AuthGate({ onLogin, onAuthenticated, busy, error, notice }) {
  const inviteToken = useMemo(() => new URLSearchParams(window.location.search).get('invite') || '', []);
  const [mode, setMode] = useState(inviteToken ? 'accept' : 'login');
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [contacts, setContacts] = useState(emptyContacts);
  const [acceptPhone, setAcceptPhone] = useState('');
  const [acceptPassword, setAcceptPassword] = useState('');
  const [acceptConfirm, setAcceptConfirm] = useState('');
  const submitLock = useRef(false);
  const fieldRevisions = useRef({});
  const [fieldErrors, setFieldErrors] = useState([]);
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState('');
  const [registrationResult, setRegistrationResult] = useState(null);

  async function submitLogin(event) {
    event.preventDefault();
    if (submitLock.current || busy) return;
    submitLock.current = true;
    setFormBusy(true);
    try { await onLogin(loginEmail.trim(), loginPassword); }
    finally { submitLock.current = false; setFormBusy(false); }
  }

  function editField(field) {
    fieldRevisions.current[field] = (fieldRevisions.current[field] || 0) + 1;
    setFieldErrors((errors) => clearEditedField(errors, field));
  }

  function updateContact(index, field, value) {
    editField(`${contacts[index].role}.${field}`);
    setContacts((current) => current.map((contact, itemIndex) => itemIndex === index ? { ...contact, [field]: value } : contact));
  }

  async function submitRegistration(event) {
    event.preventDefault();
    if (submitLock.current) return;
    setFormError('');
    setFieldErrors([]);
    setRegistrationResult(null);
    const linkedContacts = contacts.filter((contact) => contact.full_name.trim() || contact.email.trim() || contact.phone.trim());
    const validationError = validateRegistration({ fullName, email, phone, password, confirmPassword, linkedContacts });
    if (validationError) {
      const field = localPhoneErrorField(validationError, linkedContacts);
      if (field) setFieldErrors([{ field, message: validationError }]);
      else setFormError(validationError);
      return;
    }
    const revisions = { ...fieldRevisions.current };
    submitLock.current = true;
    setFormBusy(true);
    try {
      const result = await api('/auth/register', {
        method: 'POST',
        body: {
          full_name: fullName,
          email,
          phone: phone.trim(),
          password,
          linked_contacts: linkedContacts.map(({ role, full_name, email, phone, relationship }) => ({
            role, full_name, email, phone: phone.trim(), relationship,
          })),
        },
      });
      setRegistrationResult(result);
      setPassword('');
      setConfirmPassword('');
    } catch (err) {
      setFieldErrors(authFieldErrors(err.message, linkedContacts).filter(({ field }) =>
        !field || (fieldRevisions.current[field] || 0) === (revisions[field] || 0)));
    } finally {
      submitLock.current = false;
      setFormBusy(false);
    }
  }

  async function submitInvitation(event) {
    event.preventDefault();
    if (submitLock.current) return;
    setFormError('');
    setFieldErrors([]);
    if (inviteToken.length < 32 || inviteToken.length > 256) { setFormError('This invitation link is invalid. Ask for a new invitation.'); return; }
    if (!validPhone(acceptPhone)) { setFieldErrors([{ field: 'invitation.phone', message: 'Enter your phone number with country code.' }]); return; }
    const passwordError = acceptPassword !== acceptConfirm ? 'The passwords do not match.'
      : acceptPassword.length < 10 || acceptPassword.length > 128 || !/\p{L}/u.test(acceptPassword) || !/\p{Nd}/u.test(acceptPassword)
        ? 'Use 10-128 password characters including a letter and a number.' : '';
    if (passwordError) {
      setFormError(passwordError);
      return;
    }
    const revisions = { ...fieldRevisions.current };
    submitLock.current = true;
    setFormBusy(true);
    try {
      const result = await api('/auth/invitations/accept', {
        method: 'POST',
        body: { token: inviteToken, password: acceptPassword, phone: acceptPhone },
      });
      window.history.replaceState({}, document.title, window.location.pathname);
      onAuthenticated(result);
    } catch (err) {
      setFieldErrors(authFieldErrors(err.message, [], 'invitation').filter(({ field }) =>
        !field || (fieldRevisions.current[field] || 0) === (revisions[field] || 0)));
    } finally {
      submitLock.current = false;
      setFormBusy(false);
    }
  }

  return (
    <main className="login-shell pr06-auth">
      <section className={`login-card auth-card-wide ${mode === 'register' ? 'registration-card' : ''}`}>
        <img className="auth-logo" src="/lifora-logo.png" alt="LIFORA elderly care" />
        <p className="eyebrow">LIFORA · SMART ELDERLY CARE</p>
        {mode === 'accept' ? <>
          <h1>Activate your account</h1>
          <p className="muted">Set your own password to accept the Lifora invitation. This invitation link can be used only once.</p>
          <p className="field-help">Your invitation determines your account and role. Invalid, expired or already-used links cannot activate an account; ask the sender for a new link.</p>
          <form className="stack" aria-busy={formBusy} onSubmit={submitInvitation}>
            <label>Phone number (with country code)<input type="tel" autoComplete="tel" value={acceptPhone} onChange={(event) => { editField('invitation.phone'); setAcceptPhone(event.target.value); }} required maxLength={24} /></label>
            <PasswordField label="Create password" autoComplete="new-password" minLength={10} value={acceptPassword} onChange={(event) => { editField('invitation.password'); setAcceptPassword(event.target.value); }} required />
            <PasswordField label="Confirm password" autoComplete="new-password" minLength={10} error={acceptConfirm && acceptConfirm !== acceptPassword ? 'The passwords do not match.' : ''} value={acceptConfirm} onChange={(event) => setAcceptConfirm(event.target.value)} required />
            {formError && <p className="error-text" role="alert">{authMessage(formError)}</p>}
            {fieldErrors.map((item, index) => <p className="error-text" role="alert" key={index}>{authMessage(item.message)}</p>)}
            <button className="primary full" disabled={formBusy}>{formBusy ? 'Activating…' : 'Set password and continue'} <span>→</span></button>
          </form>
          <button className="auth-switch" disabled={formBusy} onClick={() => { setMode('login'); setFormError(''); setFieldErrors([]); setAcceptPassword(''); setAcceptConfirm(''); window.history.replaceState({}, document.title, window.location.pathname); }}>Back to sign in</button>
        </> : mode === 'register' ? <>
          <h1>Create patient account</h1>
          <p className="muted">Your patient account becomes active after registration. Linked contacts receive separate invitations and set their own passwords.</p>
          {registrationResult ? <div className="registration-success">
            <strong>Patient account created</strong>
            <p>{registrationResult.message}</p>
            <p>After signing in, open Profile &amp; settings to add your date of birth, gender and address. Age is calculated from your date of birth. Each linked account holder completes their own profile, including the doctor's clinic.</p>
            <p><b>Patient ID:</b> {registrationResult.patient_id}</p>
            {registrationResult.contact_invitations?.length > 0 && <div className="invitation-results">
              <h3>Linked contact invitations</h3>
              {registrationResult.contact_invitations.map((item) => <div className="invitation-result" key={`${item.role}-${item.email}`}>
                <strong>{item.role.replaceAll('_', ' ')}</strong><span>{item.email}</span><small>{item.message || (item.email_sent ? 'Invitation email sent.' : item.status.replaceAll('_', ' '))}</small>
                {item.invitation_url && <a href={item.invitation_url} target="_blank" rel="noreferrer">Open invitation link</a>}
              </div>)}
            </div>}
            <button className="primary full" onClick={() => { setMode('login'); setRegistrationResult(null); setLoginEmail(email); }}>Continue to sign in</button>
          </div> : <form className="stack" aria-busy={formBusy} onSubmit={submitRegistration}>
            <div className="auth-form-grid">
              <label>Patient full name<input value={fullName} onChange={(event) => { editField('patient.full_name'); setFullName(event.target.value); }} autoComplete="name" required maxLength={120} /></label>
              <label>Email address<input type="email" value={email} onChange={(event) => { editField('patient.email'); setEmail(event.target.value); }} autoComplete="email" required maxLength={254} /></label>
              <label>Phone number (with country code)<input required placeholder="+91…" type="tel" value={phone} onChange={(event) => { editField('patient.phone'); setPhone(event.target.value); }} autoComplete="tel" maxLength={24} /></label>
              <PasswordField label="Create password" value={password} onChange={(event) => { editField('patient.password'); setPassword(event.target.value); }} autoComplete="new-password" minLength={10} required />
              <PasswordField label="Confirm password" error={confirmPassword && confirmPassword !== password ? 'The passwords do not match.' : ''} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} autoComplete="new-password" minLength={10} required />
            </div>
            <p className="field-help">Use 10-128 password characters, including a letter and a number.</p>
            <div className="linked-contact-section">
              <div><p className="eyebrow">LINKED CARE TEAM</p><h3>Caregiver, family member and doctor</h3><p className="muted">Enter the contact details for each person you want linked to this patient. Leave a section blank if you do not have those details yet.</p></div>
              <div className="linked-contact-grid">
                {contacts.map((contact, index) => <fieldset className="linked-contact-card" key={contact.role}>
                  <legend>{CONTACT_ROLES[index].label}</legend>
                  <label>Full name<input required={Boolean(contact.full_name.trim() || contact.email.trim() || contact.phone.trim())} value={contact.full_name} onChange={(event) => updateContact(index, 'full_name', event.target.value)} maxLength={120} /></label>
                  <label>Email address<input type="email" required={Boolean(contact.full_name.trim() || contact.email.trim() || contact.phone.trim())} value={contact.email} onChange={(event) => updateContact(index, 'email', event.target.value)} maxLength={254} /></label>
                  <label>Phone (with country code)<input placeholder="+91…" type="tel" required={Boolean(contact.full_name.trim() || contact.email.trim() || contact.phone.trim())} value={contact.phone} onChange={(event) => updateContact(index, 'phone', event.target.value)} maxLength={24} /></label>
                </fieldset>)}
              </div>
            </div>
            {formError && <p className="error-text" role="alert">{authMessage(formError)}</p>}
            {fieldErrors.map((item, index) => <p className="error-text" role="alert" key={index}>{authMessage(item.message)}</p>)}
            <button className="primary full" disabled={formBusy}>{formBusy ? 'Creating account…' : 'Create patient account'} <span>→</span></button>
          </form>}
          <button className="auth-switch" disabled={formBusy || busy} onClick={() => { setMode('login'); setFormError(''); setFieldErrors([]); setRegistrationResult(null); }}>Already have an account? Sign in</button>
        </> : <>
          <h1>Welcome to Lifora</h1>
          <p className="muted">Sign in to your role-based elderly care workspace.</p>
          <form className="stack" aria-busy={busy || formBusy} onSubmit={submitLogin}>
            <label>Email address<input type="email" autoComplete="username" value={loginEmail} onChange={(event) => setLoginEmail(event.target.value)} required /></label>
            <PasswordField label="Password" autoComplete="current-password" value={loginPassword} onChange={(event) => setLoginPassword(event.target.value)} required />
            {error && <p className="error-text" role="alert">{authMessage(error)}</p>}
            {notice && <p className="inline-success" role="status">{notice}</p>}
            <button className="primary full" disabled={busy || formBusy}>{busy || formBusy ? 'Signing in…' : 'Sign in'} <span>→</span></button>
          </form>
          <div className="login-note">Use the Admin-provided credentials or your own patient / linked-contact account. Technicians and Admins are provisioned by an Admin.</div>
          <button className="auth-switch" disabled={formBusy || busy} onClick={() => { setMode('register'); setFormError(''); setFieldErrors([]); }}>New patient? Create an account</button>
        </>}
        {formError && mode !== 'accept' && mode !== 'register' && <p className="error-text" role="alert">{authMessage(formError)}</p>}
      </section>
    </main>
  );
}
