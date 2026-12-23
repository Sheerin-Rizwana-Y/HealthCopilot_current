import { useRef, useState } from 'react';
import { api } from './api.js';
import { validatePassword } from './profileValidation.js';

export default function AccountSecurity({ token, onPasswordChanged }) {
  const submitLock = useRef(false);
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    if (submitLock.current) return;
    setMessage(''); setError('');
    const validation = validatePassword(currentPassword, newPassword, confirmPassword);
    if (validation) { setError(validation); return; }
    submitLock.current = true;
    setBusy(true);
    try {
      const result = await api('/auth/change-password', {
        token, method: 'POST',
        body: { current_password: currentPassword, new_password: newPassword, confirm_password: confirmPassword },
      });
      setMessage(result.message || 'Password updated.');
      setCurrentPassword(''); setNewPassword(''); setConfirmPassword('');
      if (result.reauthenticate) onPasswordChanged?.(result.message);
    } catch (err) { setError(err.message); }
    finally { submitLock.current = false; setBusy(false); }
  }

  return <section className="panel account-security-panel">
    <div className="panel-heading"><div><p className="eyebrow">ACCOUNT SECURITY</p><h3>Change your password</h3></div></div>
    <p className="panel-description">Each caregiver, family member, doctor and technician controls their own password. Admins cannot view existing passwords.</p>
    <form className="stack security-form" onSubmit={submit}>
      <label>Current password<input type="password" autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label>
      <label>New password<input type="password" autoComplete="new-password" minLength={10} maxLength={128} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required /></label>
      <label>Confirm new password<input type="password" autoComplete="new-password" minLength={10} maxLength={128} aria-invalid={Boolean(confirmPassword && confirmPassword !== newPassword)} aria-describedby={confirmPassword && confirmPassword !== newPassword ? 'password-confirmation-error' : undefined} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} required /></label>
      {confirmPassword && confirmPassword !== newPassword && <p id="password-confirmation-error" role="alert" className="error-text">The new passwords do not match.</p>}
      {error && <p role="alert" className="error-text">{error}</p>}
      {message && <p role="status" className="inline-success">{message}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Updating…' : 'Update password'}</button>
    </form>
  </section>;
}
