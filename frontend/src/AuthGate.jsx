import { useMemo, useState } from 'react';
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
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState('');
  const [registrationResult, setRegistrationResult] = useState(null);

  function updateContact(index, field, value) {
    setContacts((current) => current.map((contact, itemIndex) => itemIndex === index ? { ...contact, [field]: value } : contact));
  }

  async function submitRegistration(event) {
    event.preventDefault();
    setFormError('');
    setRegistrationResult(null);
    const linkedContacts = contacts.filter((contact) => contact.full_name.trim() || contact.email.trim() || contact.phone.trim());
    const validationError = validateRegistration({ fullName, email, phone, password, confirmPassword, linkedContacts });
    if (validationError) {
      setFormError(validationError);
      return;
    }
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
      setFormError(err.message);
    } finally {
      setFormBusy(false);
    }
  }

  async function submitInvitation(event) {
    event.preventDefault();
    setFormError('');
    if (!validPhone(acceptPhone)) { setFormError('Enter your phone number with country code.'); return; }
    if (acceptPassword !== acceptConfirm) {
      setFormError('The passwords do not match.');
      return;
    }
    setFormBusy(true);
    try {
      const result = await api('/auth/invitations/accept', {
        method: 'POST',
        body: { token: inviteToken, password: acceptPassword, phone: acceptPhone },
      });
      window.history.replaceState({}, document.title, window.location.pathname);
      onAuthenticated(result);
    } catch (err) {
      setFormError(err.message);
    } finally {
      setFormBusy(false);
    }
  }

  return (
    <main className="login-shell">
      <section className="login-card auth-card-wide">
        <div className="brand-mark">L</div>
        <p className="eyebrow">LIFORA · SMART ELDERLY CARE</p>
        {mode === 'accept' ? <>
          <h1>Activate your account</h1>
          <p className="muted">Set your own password to accept the Lifora invitation. This invitation link can be used only once.</p>
          <form className="stack" onSubmit={submitInvitation}>
            <label>Phone number (with country code)<input type="tel" autoComplete="tel" value={acceptPhone} onChange={(event) => setAcceptPhone(event.target.value)} required maxLength={24} /></label>
            <label>Create password<input type="password" autoComplete="new-password" minLength={10} value={acceptPassword} onChange={(event) => setAcceptPassword(event.target.value)} required /></label>
            <label>Confirm password<input type="password" autoComplete="new-password" minLength={10} value={acceptConfirm} onChange={(event) => setAcceptConfirm(event.target.value)} required /></label>
            {formError && <p className="error-text">{formError}</p>}
            <button className="primary full" disabled={formBusy}>{formBusy ? 'Activating…' : 'Set password and continue'} <span>→</span></button>
          </form>
        </> : mode === 'register' ? <>
          <h1>Create patient account</h1>
          <p className="muted">Your patient account becomes active after registration. Linked contacts receive separate invitations and set their own passwords.</p>
          {registrationResult ? <div className="registration-success">
            <strong>Patient account created</strong>
            <p>{registrationResult.message}</p>
            <p><b>Patient ID:</b> {registrationResult.patient_id}</p>
            {registrationResult.contact_invitations?.length > 0 && <div className="invitation-results">
              <h3>Linked contact invitations</h3>
              {registrationResult.contact_invitations.map((item) => <div className="invitation-result" key={`${item.role}-${item.email}`}>
                <strong>{item.role.replaceAll('_', ' ')}</strong><span>{item.email}</span><small>{item.message || (item.email_sent ? 'Invitation email sent.' : item.status.replaceAll('_', ' '))}</small>
                {item.invitation_url && <a href={item.invitation_url} target="_blank" rel="noreferrer">Open invitation link</a>}
              </div>)}
            </div>}
            <button className="primary full" onClick={() => { setMode('login'); setRegistrationResult(null); setLoginEmail(email); }}>Continue to sign in</button>
          </div> : <form className="stack" onSubmit={submitRegistration}>
            <div className="auth-form-grid">
              <label>Patient full name<input value={fullName} onChange={(event) => setFullName(event.target.value)} autoComplete="name" required maxLength={120} /></label>
              <label>Email address<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" required maxLength={254} /></label>
              <label>Phone number (with country code)<input required placeholder="+91…" type="tel" value={phone} onChange={(event) => setPhone(event.target.value)} autoComplete="tel" maxLength={24} /></label>
              <label>Create password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" minLength={10} required /></label>
              <label>Confirm password<input type="password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} autoComplete="new-password" minLength={10} required /></label>
            </div>
            <div className="linked-contact-section">
              <div><p className="eyebrow">LINKED CARE TEAM</p><h3>Caregiver, family member and doctor</h3><p className="muted">Enter the contact details for each person you want linked to this patient. Leave a section blank if you do not have those details yet.</p></div>
              <div className="linked-contact-grid">
                {contacts.map((contact, index) => <section className="linked-contact-card" key={contact.role}>
                  <strong>{CONTACT_ROLES[index].label}</strong>
                  <label>Full name<input value={contact.full_name} onChange={(event) => updateContact(index, 'full_name', event.target.value)} maxLength={120} /></label>
                  <label>Email address<input type="email" value={contact.email} onChange={(event) => updateContact(index, 'email', event.target.value)} maxLength={254} /></label>
                  <label>Phone (with country code)<input placeholder="+91…" type="tel" value={contact.phone} onChange={(event) => updateContact(index, 'phone', event.target.value)} maxLength={24} /></label>
                </section>)}
              </div>
            </div>
            {formError && <p className="error-text">{formError}</p>}
            <button className="primary full" disabled={formBusy}>{formBusy ? 'Creating account…' : 'Create patient account'} <span>→</span></button>
          </form>}
          <button className="auth-switch" onClick={() => { setMode('login'); setFormError(''); setRegistrationResult(null); }}>Already have an account? Sign in</button>
        </> : <>
          <h1>Welcome to Lifora</h1>
          <p className="muted">Sign in to your role-based elderly care workspace.</p>
          <form className="stack" onSubmit={(event) => { event.preventDefault(); onLogin(loginEmail.trim(), loginPassword); }}>
            <label>Email address<input type="email" autoComplete="username" value={loginEmail} onChange={(event) => setLoginEmail(event.target.value)} required /></label>
            <label>Password<input autoComplete="current-password" type="password" value={loginPassword} onChange={(event) => setLoginPassword(event.target.value)} required /></label>
            {error && <p className="error-text" role="alert">{error}</p>}
            {notice && <p className="inline-success" role="status">{notice}</p>}
            <button className="primary full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'} <span>→</span></button>
          </form>
          <div className="login-note">Use the Admin-provided credentials or your own patient / linked-contact account. Technicians and Admins are provisioned by an Admin.</div>
          <button className="auth-switch" onClick={() => { setMode('register'); setFormError(''); }}>New patient? Create an account</button>
        </>}
        {formError && mode !== 'accept' && mode !== 'register' && <p className="error-text">{formError}</p>}
      </section>
      <div className="login-side">
        <div className="side-orbit orbit-one" /><div className="side-orbit orbit-two" />
        <div className="side-copy"><span className="side-label">DESIGNED AROUND CARE</span><h2>More context.<br />Clearer care.</h2><p>Bring wearable readings, care-team connections and medical reports into one secure workspace.</p></div>
        <div className="side-footer"><span className="status-dot" /> Lifora account portal <span>•</span> Secure role-based access</div>
      </div>
    </main>
  );
}
