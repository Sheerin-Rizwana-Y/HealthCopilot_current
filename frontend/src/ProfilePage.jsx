import { useEffect, useState } from 'react';
import { api, formatDate } from './api.js';
import AccountSecurity from './AccountSecurity.jsx';
import { validateProfile } from './profileValidation.js';
import './profile.css';

const words = (value) => (value || '').replaceAll('_', ' ');
const shown = (value) => value || 'Not recorded';
const editable = (p) => ({ full_name: p.full_name || '', phone: p.phone || '', date_of_birth: p.date_of_birth || '', gender: p.gender || '', address: p.address || '', ...(p.role === 'doctor' ? { hospital_clinic: p.hospital_clinic || '' } : {}) });

export default function ProfilePage({ token, onUpdated, onPasswordChanged }) {
  const [profile, setProfile] = useState(null);
  const [links, setLinks] = useState(null);
  const [draft, setDraft] = useState(null);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [linkError, setLinkError] = useState('');
  const [notice, setNotice] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let live = true;
    setProfile(null); setLinks(null); setError(''); setLinkError('');
    api('/profile', { token }).then((p) => { if (live) { setProfile(p); setDraft(editable(p)); } }).catch((e) => { if (live) setError(e.message); });
    api('/profile/links', { token }).then((p) => { if (live) setLinks(p); }).catch((e) => { if (live) setLinkError(e.message); });
    return () => { live = false; };
  }, [token, reload]);
  const change = (key, value) => setDraft((d) => ({ ...d, [key]: value }));
  async function save(event) {
    event.preventDefault(); setError(''); setNotice('');
    const validation = validateProfile(draft);
    if (validation) { setError(validation); return; }
    setBusy(true);
    try {
      const p = await api('/profile', { token, method: 'PATCH', body: { ...draft, date_of_birth: draft.date_of_birth || null } });
      setProfile(p); setDraft(editable(p)); setEditing(false); setNotice('Profile saved.'); onUpdated?.(p);
      api('/profile/links', { token }).then(setLinks).catch((e) => setLinkError(e.message));
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  if (!profile) return <section className="panel" aria-live="polite">{error ? <><p role="alert">{error}</p><button onClick={() => setReload((n) => n + 1)}>Retry profile</button></> : <p>Loading your profile...</p>}</section>;
  function field(key, label, type = 'text', maxLength = 120) {
    return <label>{label}{editing ? <input name={key} type={type} value={draft[key]} onChange={(e) => change(key, e.target.value)} maxLength={maxLength} required={['full_name', 'phone'].includes(key)} {...(type === 'date' ? { min: '1900-01-01', max: new Date().toISOString().slice(0, 10) } : {})} /> : <span>{shown(profile[key])}</span>}</label>;
  }
  return <div className="profile-page">
    <section className="panel profile-header"><div><p className="eyebrow">YOUR ACCOUNT</p><h2>{profile.full_name || 'Your profile'}</h2><p>{words(profile.role)} &middot; {profile.account_status}</p></div><button className="secondary" onClick={() => { setDraft(editable(profile)); setEditing(true); setNotice(''); setError(''); }} disabled={editing}>Edit profile</button></section>
    {profile.phone_state !== 'available' && <p className="profile-notice" role="status">{profile.phone_state === 'unavailable' ? 'Your saved phone could not be read. Contact an administrator if this continues.' : 'Your account is missing a phone number. Add one with country code when editing your profile.'}</p>}
    {error && <p className="inline-error" role="alert">{error}</p>}
    {notice && <p className="inline-success" role="status">{notice}</p>}
    <form onSubmit={save} className="panel profile-details" aria-label="Profile information">
      <h3>Personal information</h3>
      <div className="profile-grid">
        {field('full_name', 'Full name')}{field('date_of_birth', 'Date of birth', 'date')}
        <label>Age<span>{profile.age ?? 'Not recorded'}{profile.age !== null && ' years'}</span></label>
        <label>Gender{editing ? <select name="gender" value={draft.gender} onChange={(e) => change('gender', e.target.value)}><option value="">Not recorded</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option><option value="prefer_not_to_say">Prefer not to say</option></select> : <span>{shown(words(profile.gender))}</span>}</label>
      </div>
      <h3>Contact information</h3>
      <div className="profile-grid">
        <label>Email address<span>{shown(profile.email)}</span><small>Email is read-only until verified email changes are supported.</small></label>
        {field('phone', 'Phone number (with country code)', 'tel', 24)}
        <label className="profile-wide">Address{editing ? <textarea name="address" rows={3} value={draft.address} onChange={(e) => change('address', e.target.value)} maxLength={500} autoComplete="street-address" /> : <span>{shown(profile.address)}</span>}</label>
        {profile.role === 'doctor' && field('hospital_clinic', 'Hospital or clinic', 'text', 200)}
      </div>
      {editing && <div className="profile-actions"><button className="primary" disabled={busy}>{busy ? 'Saving...' : 'Save changes'}</button><button className="secondary" type="button" disabled={busy} onClick={() => { setDraft(editable(profile)); setEditing(false); setError(''); }}>Cancel</button></div>}
    </form>
    <section className="panel"><h3>Account details</h3><dl className="profile-grid">{[['User ID', profile.user_id], ['Assigned role', words(profile.role)], ['Account status', profile.account_status], ['Created', formatDate(profile.created_at)], ['Last updated', formatDate(profile.updated_at)]].map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>{profile.role === 'technician' && <p>No technical assignments are recorded for this profile. Patient records are restricted.</p>}{profile.role === 'admin' && <p>Manage accounts, invitations and status in User management.</p>}</section>
    <section className="panel"><h3>{profile.role === 'patient' ? 'Linked care team' : 'Linked patients'}</h3>
      {linkError ? <><p role="alert">{linkError}</p><button className="secondary" onClick={() => setReload((n) => n + 1)}>Retry</button></> : !links ? <p role="status">Loading associations...</p> : links.patients.length === 0 ? <p>No authorized patient associations.</p> : links.patients.map((patient) => <article className="profile-linked" key={patient.patient_id}>
        <h4>{patient.display_name || patient.patient_id}</h4><small>{patient.patient_id}</small>
        {patient.relationship && <p>Relationship: {patient.relationship}</p>}
        {profile.role === 'patient' && (patient.accounts.length ? <ul>{patient.accounts.map((account) => <li key={account.user_id}><strong>{account.full_name || account.user_id}</strong> &middot; {words(account.role)} &middot; {account.account_status}</li>)}</ul> : <p>No accounts have accepted an invitation or been assigned by an Admin.</p>)}
        {patient.emergency_contacts && <><h4>Emergency contacts &middot; read-only</h4>{patient.emergency_contacts_unavailable ? <p>Contacts could not be decrypted. Ask an administrator for help.</p> : patient.emergency_contacts.length ? <ul>{patient.emergency_contacts.map((contact) => <li key={contact.contact_id}>{contact.name} &middot; {contact.relationship} &middot; {contact.phone}</li>)}</ul> : <p>No emergency contacts recorded.</p>}</>}
        {patient.medical_history && <><h4>Existing medical history</h4><p>Latest 100 entries. Verification and source are shown as recorded.</p>{patient.medical_history.length ? <ul>{patient.medical_history.map((entry, index) => <li key={index}><strong>{entry.name}</strong> &middot; {words(entry.verification_status)} &middot; {words(entry.source)}<p>{entry.details}</p></li>)}</ul> : <p>No medical history recorded.</p>}</>}
      </article>)}
    </section>
    <AccountSecurity token={token} onPasswordChanged={onPasswordChanged} />
  </div>;
}
