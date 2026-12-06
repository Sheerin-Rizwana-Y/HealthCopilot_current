import { useEffect, useState } from 'react';
import { api, formatDate } from './api.js';

const INVITABLE_ROLES = ['caregiver', 'family_member', 'doctor', 'technician', 'admin'];

export default function AdminUsers({ token, patients }) {
  const [users, setUsers] = useState([]);
  const [invitations, setInvitations] = useState([]);
  const [contactRequests, setContactRequests] = useState([]);
  const [drafts, setDrafts] = useState({});
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('technician');
  const [patientIds, setPatientIds] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [generatedLink, setGeneratedLink] = useState('');

  async function load() {
    const [userRows, invitationRows, contactRows] = await Promise.all([
      api('/admin/users', { token }),
      api('/admin/invitations', { token }),
      api('/admin/patient-contacts', { token }),
    ]);
    setUsers(userRows);
    setInvitations(invitationRows);
    setContactRequests(contactRows);
    setDrafts(Object.fromEntries(userRows.map((item) => [item.username, {
      role: item.role,
      is_active: item.is_active,
      patient_ids: item.patient_ids || [],
    }])));
  }

  useEffect(() => { load().catch((err) => setError(err.message)); }, [token]);

  function updateDraft(username, key, value) {
    setDrafts((current) => ({ ...current, [username]: { ...current[username], [key]: value } }));
  }

  async function invite(event) {
    event.preventDefault(); setBusy(true); setError(''); setNotice(''); setGeneratedLink('');
    try {
      const result = await api('/admin/users/invite', {
        token, method: 'POST',
        body: { full_name: fullName, email, role, patient_ids: ['technician', 'admin'].includes(role) ? [] : patientIds },
      });
      setGeneratedLink(result.invitation_url || '');
      setNotice(result.email_sent ? `Invitation email sent to ${email}.` : `Invitation created for ${email}. Copy and share the secure link below.`);
      setFullName(''); setEmail(''); setPatientIds([]);
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function saveUser(username) {
    const draft = drafts[username];
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api(`/admin/users/${encodeURIComponent(username)}`, {
        token, method: 'PATCH', body: draft,
      });
      setNotice(`Updated ${result.email || result.username}.`);
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function assignContact(contactId) {
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api(`/admin/patient-contacts/${contactId}/assign`, { token, method: 'POST' });
      setNotice(`Linked ${result.email} to patient ${result.patient_id}.`);
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function rotateLink(invitationId) {
    setBusy(true); setError(''); setNotice(''); setGeneratedLink('');
    try {
      const result = await api(`/admin/invitations/${invitationId}/link`, { token, method: 'POST' });
      setGeneratedLink(result.invitation_url || '');
      setNotice('A new invitation link has been generated. The previous link is now invalid.');
      await load();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function copyLink() {
    try { await navigator.clipboard.writeText(generatedLink); setNotice('Invitation link copied.'); }
    catch { setNotice('Select and copy the invitation link shown below.'); }
  }

  return <div className="admin-users-page">
    <section className="panel">
      <div className="panel-heading"><div><p className="eyebrow">ADMIN CONTROL CENTRE</p><h3>User management</h3></div><button className="secondary small-button" onClick={() => load().catch((err) => setError(err.message))}>Refresh</button></div>
      <p className="panel-description">Manage patient-linked accounts, role assignments and technician access. Deactivation is reversible; user records are retained.</p>
      {error && <p className="inline-error">{error}</p>}
      {notice && <p className="inline-success">{notice}</p>}
      {generatedLink && <div className="generated-link"><label>Secure invitation link<input readOnly value={generatedLink} onFocus={(event) => event.target.select()} /></label><button className="secondary small-button" onClick={copyLink}>Copy link</button></div>}
      <form className="admin-invite-form" onSubmit={invite}>
        <h4>Invite or provision an account</h4>
        <label>Full name<input value={fullName} onChange={(event) => setFullName(event.target.value)} required maxLength={120} /></label>
        <label>Email address<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required maxLength={254} /></label>
        <label>Role<select value={role} onChange={(event) => { setRole(event.target.value); if (['technician', 'admin'].includes(event.target.value)) setPatientIds([]); }}>
          {INVITABLE_ROLES.map((item) => <option key={item} value={item}>{item.replaceAll('_', ' ')}</option>)}
        </select></label>
        <label>Patient access <span className="muted-inline">(optional)</span><select multiple value={patientIds} disabled={['technician', 'admin'].includes(role)} onChange={(event) => setPatientIds(Array.from(event.target.selectedOptions, (option) => option.value))}>
          {patients.map((patient) => <option key={patient.patient_id} value={patient.patient_id}>{patient.display_name} · {patient.patient_id}</option>)}
        </select></label>
        <button className="primary" disabled={busy}>Create invitation</button>
        <p className="micro-note">Technicians are provisioned only by Admin. Admin accounts are never available through public registration.</p>
      </form>
    </section>

    <section className="panel">
      <div className="panel-heading"><div><p className="eyebrow">REGISTERED ACCOUNTS</p><h3>All users <span className="count-bubble">{users.length}</span></h3></div></div>
      <div className="admin-user-list">
        {users.map((item) => {
          const draft = drafts[item.username] || { role: item.role, is_active: item.is_active, patient_ids: item.patient_ids || [] };
          return <article className="admin-user-row" key={item.username}>
            <div className="admin-user-heading"><div><strong>{item.full_name || item.email || item.username}</strong><span>{item.email || item.username}</span></div><span className={`account-state ${item.is_active ? 'active' : 'inactive'}`}>{item.is_active ? 'Active' : 'Deactivated'}</span></div>
            <div className="admin-user-fields">
              <label>Role<select disabled={['patient', 'admin'].includes(item.role)} value={draft.role} onChange={(event) => updateDraft(item.username, 'role', event.target.value)}>
                {(item.role === 'patient' ? ['patient'] : INVITABLE_ROLES).map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
              </select></label>
              <label>Patient assignments<select multiple disabled={['technician', 'admin', 'patient'].includes(draft.role)} value={draft.patient_ids} onChange={(event) => updateDraft(item.username, 'patient_ids', Array.from(event.target.selectedOptions, (option) => option.value))}>
                {patients.map((patient) => <option key={patient.patient_id} value={patient.patient_id}>{patient.display_name} · {patient.patient_id}</option>)}
              </select></label>
              <label className="admin-active-toggle"><input type="checkbox" disabled={item.role === 'admin'} checked={draft.is_active} onChange={(event) => updateDraft(item.username, 'is_active', event.target.checked)} /> Account active</label>
            </div>
            <div className="admin-user-footer"><small>Created {formatDate(item.created_at)} · {item.patient_ids?.length || 0} patient link(s)</small><button className="secondary small-button" disabled={busy} onClick={() => saveUser(item.username)}>Save changes</button></div>
          </article>;
        })}
        {users.length === 0 && <p className="muted">No accounts found.</p>}
      </div>
    </section>

    <section className="panel">
      <div className="panel-heading"><div><p className="eyebrow">PATIENT-LINKED CONTACTS</p><h3>Existing accounts awaiting assignment <span className="count-bubble">{contactRequests.length}</span></h3></div></div>
      <p className="panel-description">If a patient entered an email that already belongs to a Lifora user, link that existing account here. The account holder keeps their own password.</p>
      <div className="admin-invitation-list">
        {contactRequests.map((item) => <article className="admin-invitation-row" key={item.contact_id}>
          <div><strong>{item.full_name} · {item.role?.replaceAll('_', ' ')}</strong><span>{item.email}</span><small>{item.patient_id} · {item.relationship || 'relationship not specified'}</small></div>
          <button className="secondary small-button" disabled={busy} onClick={() => assignContact(item.contact_id)}>Assign patient access</button>
        </article>)}
        {contactRequests.length === 0 && <p className="muted">No existing-account contact requests need assignment.</p>}
      </div>
    </section>

    <section className="panel">
      <div className="panel-heading"><div><p className="eyebrow">INVITATION WORKFLOW</p><h3>Pending and recent invitations</h3></div></div>
      <div className="admin-invitation-list">
        {invitations.map((item) => <article className="admin-invitation-row" key={item.invitation_id}>
          <div><strong>{item.full_name || item.email}</strong><span>{item.email} · {item.role?.replaceAll('_', ' ')}</span><small>{item.status} · Expires {formatDate(item.expires_at)}</small></div>
          {item.status === 'pending' && <button className="secondary small-button" disabled={busy} onClick={() => rotateLink(item.invitation_id)}>Generate new link</button>}
        </article>)}
        {invitations.length === 0 && <p className="muted">No invitations have been created.</p>}
      </div>
    </section>
  </div>;
}
