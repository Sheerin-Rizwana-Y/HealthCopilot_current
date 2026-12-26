import { useEffect, useRef, useState } from 'react';
import { api } from './api.js';
import { createCommand, commandOptions } from './clinicalCommands.js';

export function useClinicalCommand(token, onRefresh) {
  const current = useRef(false), controller = useRef(null), locked = useRef(false), pending = useRef(null);
  const [state, setState] = useState({ busy: false, retry: false, message: '' });
  useEffect(() => { current.current = true; controller.current = new AbortController(); return () => { current.current = false; controller.current.abort(); pending.current = null; }; }, [token]);
  async function send(path, body) {
    if (locked.current || !current.current) return false;
    if (!pending.current) pending.current = createCommand(path, body);
    locked.current = true; setState({ busy: true, retry: false, message: '' });
    try {
      await api(pending.current.path, commandOptions(pending.current, token, controller.current.signal));
      if (!current.current) return false;
      pending.current = null; setState({ busy: false, retry: false, message: 'Saved. Authoritative refresh requested.' }); window.dispatchEvent(new CustomEvent('lifora-clinical-command', { detail: { token, message: 'Saved. Authoritative refresh requested.' } })); onRefresh?.(); return true;
    } catch (error) {
      if (!current.current || error.name === 'AbortError') return false;
      const conflict = error.status === 409;
      const uncertain = !error.status || error.status >= 500;
      if (!uncertain) pending.current = null;
      setState({ busy: false, retry: uncertain, message: conflict ? 'Record changed. Authoritative information is being refreshed. Review it before submitting a new action.' : uncertain ? 'The outcome is uncertain. Retry the identical request before starting another action.' : error.message });
      if (conflict) { window.dispatchEvent(new CustomEvent('lifora-clinical-command', { detail: { token, message: 'Record conflict: authoritative information is being refreshed. Review it before submitting again.' } })); onRefresh?.(); }
      return false;
    } finally { locked.current = false; }
  }
  return { ...state, send, retrySame: () => send(), disabled: state.busy || state.retry };
}
export function CommandFeedback({ command }) {
  return <>{command.message && <p role="status">{command.message}</p>}{command.retry && <button className="secondary" disabled={command.busy} onClick={command.retrySame}>Retry identical request</button>}</>;
}
export function CommandForm({ token, path, build, onSaved, children, label = 'Save', className = '' }) {
  const command = useClinicalCommand(token, onSaved);
  const [validation, setValidation] = useState('');
  async function submit(event) {
    event.preventDefault(); setValidation('');
    try { await command.send(path, build(Object.fromEntries(new FormData(event.currentTarget)))); }
    catch { setValidation('Check the entered values. The request could not be prepared.'); }
  }
  return <div className={className}><form onSubmit={submit}><fieldset disabled={command.disabled}>{children}<button className="primary" type="submit">{command.busy ? 'Saving...' : label}</button></fieldset></form>{validation && <p role="alert">{validation}</p>}<CommandFeedback command={command} /></div>;
}
export function Field({ label, name, value = '', type = 'text', required = false, ...props }) {
  return <label>{label}<input name={name} type={type} defaultValue={value ?? ''} required={required} {...props} /></label>;
}
