import { useEffect, useRef, useState } from 'react';
import { api, reportBlob, formatDate } from './api.js';

import { can } from './permissions.js';

export default function ReportsPanel({ patientId, token, user }) {
  const [reports, setReports] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [file, setFile] = useState(null);
  const [category, setCategory] = useState('general');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [refreshError, setRefreshError] = useState('');
  const [viewer, setViewer] = useState(null);
  const alive = useRef(true);
  const urls = useRef(new Set());
  const input = useRef(null);
  const permitted = can(user?.role, 'reports');
  const base = `/patients/${encodeURIComponent(patientId)}/reports`;

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; urls.current.forEach(URL.revokeObjectURL); urls.current.clear(); };
  }, []);

  useEffect(() => {
    if (!permitted || !patientId) return;
    let cancelled = false;
    let timer;
    async function refresh() {
      try {
        const rows = await api(base, { token });
        if (!cancelled) { setReports(rows); setLoaded(true); setRefreshError(''); }
      } catch (e) { if (!cancelled) setRefreshError(e.message); }
      finally { if (!cancelled) timer = setTimeout(refresh, 3000); }
    }
    refresh();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [base, token, permitted, patientId]);

  async function perform(task) {
    setBusy(true); setError(''); setMessage('');
    try { await task(); }
    catch (e) { if (alive.current) setError(e.message); }
    finally { if (alive.current) setBusy(false); }
  }

  async function upload(event) {
    event.preventDefault();
    if (!file) return;
    await perform(async () => {
      const body = new FormData(); body.append('file', file); body.append('category', category);
      const result = await api(base, { token, method: 'POST', body });
      if (!alive.current) return;
      setMessage(result.message); setFile(null); if (input.current) input.current.value = '';
      const rows = await api(base, { token });
      if (alive.current) setReports(rows);
    });
  }

  async function openReport(report, download = false) {
    await perform(async () => {
      const blob = await reportBlob(`${base}/${encodeURIComponent(report.report_id)}/${download ? 'download' : 'view'}`, token);
      if (!alive.current) return;
      const url = URL.createObjectURL(blob); urls.current.add(url);
      if (download) {
        const link = document.createElement('a'); link.href = url;
        link.download = report.original_filename || 'report.pdf'; link.click();
        setTimeout(() => { URL.revokeObjectURL(url); urls.current.delete(url); }, 1000);
      } else {
        if (viewer) { URL.revokeObjectURL(viewer.url); urls.current.delete(viewer.url); }
        setViewer({ url, name: report.original_filename });
      }
    });
  }

  if (!permitted) return <p role="status">Your role does not have access to medical reports.</p>;
  if (!patientId) return <p>Select an authorized patient to view reports.</p>;
  return <section className="page-grid">
    <div className="panel">
      <h3>Upload medical report</h3>
      <p>Text-based PDFs are stored securely before background indexing. Reports remain available if indexing fails.</p>
      <form className="stack" onSubmit={upload}>
        <label>PDF report<input ref={input} type="file" accept="application/pdf,.pdf" disabled={busy} required onChange={e => setFile(e.target.files?.[0] || null)} /></label>
        <label>Category<select value={category} onChange={e => setCategory(e.target.value)} disabled={busy}>
          {['general', 'laboratory', 'discharge', 'prescription', 'imaging', 'other'].map(value => <option key={value} value={value}>{value}</option>)}
        </select></label>
        <button className="primary" disabled={busy || !file}>{busy ? 'Working…' : 'Upload report'}</button>
      </form>
      <p className="micro-note">Synthetic-only upload restrictions remain in effect unless explicitly enabled by your administrator.</p>
      {busy && <p role="status">Uploading or processing your request…</p>}
      {message && <p role="status">{message}</p>}
      {error && <p role="alert" className="text-danger">{error}</p>}
      {refreshError && <p role="alert" className="text-danger">{refreshError}</p>}
    </div>
    <div className="panel">
      <h3>Uploaded reports</h3>
      {!loaded && !refreshError && <p role="status">Loading authorized reports...</p>}
      {refreshError && <p role="status">Report availability is unknown. Previously loaded entries may be out of date.</p>}
      {loaded && !refreshError && !reports.length && <p>No reports uploaded yet.</p>}
      <div className="report-list">{reports.map(report => <article className="report-row" key={report.report_id}>
        <div className="report-copy"><strong>{report.original_filename}</strong>
          <p>{formatDate(report.created_at)} · {report.category || 'Uncategorized'}</p>
          <small>Uploaded by {report.uploader_name || 'Not recorded'}{report.uploader_role ? ` (${report.uploader_role})` : ''}</small>
          <p>Processing: <b>{report.index_status}</b></p>
          {report.index_error && <p className="text-danger">{report.index_error}</p>}
          <div className="report-actions">
            <button className="secondary small-button" disabled={busy} onClick={() => openReport(report)}>View</button>
            <button className="secondary small-button" disabled={busy} onClick={() => openReport(report, true)}>Download</button>
            {report.index_status === 'failed' && <button className="secondary small-button" disabled={busy} onClick={() => perform(async () => {
              const result = await api(`${base}/${encodeURIComponent(report.report_id)}/retry`, { token, method: 'POST' });
              if (alive.current) { setReports(rows => rows.map(row => row.report_id === report.report_id ? result.report : row)); setMessage('Processing queued again.'); }
            })}>Retry processing</button>}
          </div>
        </div>
      </article>)}</div>
    </div>
    {viewer && <div className="panel report-viewer">
      <div className="panel-heading"><h3>{viewer.name}</h3><button className="secondary" onClick={() => {
        URL.revokeObjectURL(viewer.url); urls.current.delete(viewer.url); setViewer(null);
      }}>Close viewer</button></div>
      <iframe title={`Report: ${viewer.name}`} src={viewer.url} />
      <p className="micro-note">If your browser cannot display this PDF, use Download.</p>
    </div>}
  </section>;
}
