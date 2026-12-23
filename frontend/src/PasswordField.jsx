import { useId, useState } from 'react';
// Adapted from the supplied frontend ZIP password control; see PR06_AUTH_UI.md.
export default function PasswordField({ label, value, onChange, autoComplete, minLength, maxLength = 128, error, required = true }) {
  const id = useId();
  const [shown, setShown] = useState(false);
  const errorId = `${id}-error`;
  return (
    <div className="auth-field">
      <label htmlFor={id}>{label}</label>
      <div className="password-wrap">
        <input id={id} type={shown ? 'text' : 'password'} autoComplete={autoComplete} minLength={minLength} maxLength={maxLength} value={value} onChange={onChange} required={required} aria-invalid={error ? 'true' : undefined} aria-describedby={error ? errorId : undefined} />
        <button type="button" className="password-toggle" onClick={() => setShown((current) => !current)} aria-pressed={shown} aria-label={`${shown ? 'Hide' : 'Show'} ${label.toLowerCase()}`}>{shown ? 'Hide' : 'Show'}</button>
      </div>
      {error && <p className="field-error" id={errorId} role="alert">{error}</p>}
    </div>
  );
}
