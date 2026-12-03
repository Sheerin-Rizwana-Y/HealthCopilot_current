import { useState } from 'react';
import { api } from './api.js';

export default function AccountSecurity({ token }) {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    setMessage(''); setError('');
    if (newPassword !== confirmPassword) { setError('The new passwords do not match.'); return; }
    setBusy(true);
    try {
      const result = await api('/auth/change-password', {
        token, method: 'POST',
        body: { current_password: currentPassword, new_password: newPassword },
      });
      setMessage(result.message || 'Password updated.');
      setCurrentPassword(''); setNewPassword(''); setConfirmPassword('');
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <section className="panel account-security-panel">
    <div className="panel-heading"><div><p className="eyebrow">ACCOUNT SECURITY</p><h3>Change your password</h3></div></div>
    <p className="panel-description">Each caregiver, family member, doctor and technician controls their own password. Admins cannot view existing passwords.</p>
    <form className="stack security-form" onSubmit={submit}>
      <label>Current password<input type="password" autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label>
      <label>New password<input type="password" autoComplete="new-password" minLength={10} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required /></label>
      <label>Confirm new password<input type="password" autoComplete="new-password" minLength={10} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} required /></label>
      {error && <p className="error-text">{error}</p>}
      {message && <p className="inline-success">{message}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Updating…' : 'Update password'}</button>
    </form>
  </section>;
}
