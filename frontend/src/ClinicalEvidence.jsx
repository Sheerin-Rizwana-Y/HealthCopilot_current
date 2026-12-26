import { useEffect, useRef, useState } from 'react';
import { api, formatDate } from './api.js';
import { patientPath, readable } from './clinicalRead.js';
import { useClinicalRead, ReadState } from './ClinicalRead.jsx';
import { localAIRequest } from './clinicalCommands.js';

export function useEvidenceRequest(token) {
  const request = useRef(null), generation = useRef(0), alive = useRef(false);
  const [state, setState] = useState({});
  useEffect(() => { alive.current = true; return () => { alive.current = false; generation.current++; request.current?.abort(); }; }, [token]);
  async function send(path, body) {
    request.current?.abort(); request.current = new AbortController(); const version = ++generation.current;
    setState({ busy: true });
    try { const data = await api(path, { token, method: 'POST', body, signal: request.current.signal }); if (alive.current && generation.current === version) setState({ data }); }
    catch (error) { if (alive.current && generation.current === version && error.name !== 'AbortError') setState({ error: error.status === 409 ? 'Evidence changed. Previous context and citations were discarded. Request fresh evidence.' : error.status >= 500 ? 'Evidence service is unavailable. No explanation has been generated.' : error.message }); }
  }
  return { ...state, send };
}
export function Facts({ value }) {
  if (value == null) return <span>Not recorded</span>;
  if (typeof value !== 'object') return <span>{typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value)}</span>;
  if (Array.isArray(value)) return value.length ? <ul>{value.map((item, i) => <li key={i}><Facts value={item} /></li>)}</ul> : <span>None recorded</span>;
  // Do not render internal locations, identifiers, command metadata or other recipients.
  const entries = Object.entries(value).filter(([key]) => !/(^_|path|directory|token|fingerprint|command|sha256|patient_id|username|recipients|delivery|contact|email|phone)/i.test(key));
  return <dl className="clinical-facts">{entries.map(([key, item]) => <div key={key}><dt>{readable(key)}</dt><dd><Facts value={key === 'source_file' && typeof item === 'string' ? item.split(String.fromCharCode(92)).pop().split('/').pop() : item} /></dd></div>)}</dl>;
}
export function EvidenceAvailability({ data }) {
  return <div className="clinical-card"><p>Evidence state: <strong>{readable(data.state)}</strong></p>{data.recovered && <p>Recovered generation: report coverage may be incomplete.</p>}{data.membership_complete === false && <p>Incomplete report coverage. Some indexed reports are not represented in the available evidence.</p>}{data.coverage && <p>Coverage: {readable(data.coverage)}</p>}{data.reason && <p>Availability reason: {readable(data.reason)}</p>}<p>Candidate report matches are not verified clinical conclusions.</p></div>;
}
export function ReportEvidence({ patientId, token }) {
  const base = patientPath(patientId, 'report-index');
  const index = useClinicalRead(base, token), request = useEvidenceRequest(token);
  return <section className="panel clinical-evidence"><h3>Report evidence availability</h3><ReadState resource={index} title="Report index">{data => <EvidenceAvailability data={data} />}</ReadState><button className="secondary" onClick={index.retry}>Refresh index availability</button><p>Report viewing and download remain available independently of indexing status.</p>
    <form onSubmit={event => { event.preventDefault(); const f = new FormData(event.currentTarget); request.send(patientPath(patientId, 'report-retrieval'), { query: f.get('query').trim(), top_k: 3 }); }}><label>Search your indexed report evidence<textarea name="query" required maxLength={2000} /></label><button className="primary" disabled={request.busy}>Retrieve report evidence</button></form>{request.error && <p role="alert">{request.error}</p>}{request.busy && <p role="status">Retrieving evidence...</p>}{request.data && <><EvidenceAvailability data={request.data} />{request.data.items?.map((item, i) => <article className="clinical-card" key={item.chunk_id || i}><h4>Report candidate {i + 1}</h4><p>{String(item.source_file || '').split(/[\/]/).pop()} - Page {item.page ?? 'Not recorded'}</p><p>{item.text}</p><p>Similarity is not clinical confidence.</p></article>)}</>}
  </section>;
}
export default function AIAssistance({ patientId, token }) {
  const request = useEvidenceRequest(token);
  const result = request.data, context = result?.context || (result?.sources ? result : null);
  const sources = context?.sources || [];
  const validAnswer = result?.answer && result.answer.citations.every(id => sources.some(source => source.source_id === id));
  return <section className="panel clinical-ai"><h3>AI assistance and recorded evidence</h3><p>Local deterministic summaries are the default. They are not an offline language model, diagnosis or treatment advice. Cloud/provider requests and research inference are disabled in this interface.</p>
    <form onSubmit={event => { event.preventDefault(); const f = Object.fromEntries(new FormData(event.currentTarget)); const body = localAIRequest(f); const contextOnly = event.nativeEvent.submitter?.value === 'context'; if (contextOnly) delete body.mode; request.send(patientPath(patientId, 'ai/' + (contextOnly ? 'context' : 'explanations')), body); }}><label>Your question<textarea name="question" required maxLength={2000} /></label><div className="clinical-form-grid"><label>Evidence topic<select name="topic"><option value="">Select relevant topics automatically</option>{['vitals','reports','symptoms','pain','monitoring','measurements','conditions','notes','medications','alerts'].map(topic => <option key={topic}>{topic}</option>)}</select></label><label>Recent days<input name="days" type="number" min="1" max="90" defaultValue="7" required /></label></div><div className="clinical-pages"><button className="secondary" name="operation" value="context" disabled={request.busy}>View recorded context</button><button className="primary" name="operation" value="explanations" disabled={request.busy}>Explain locally</button></div></form>
    {request.busy && <p role="status">Loading authorized evidence...</p>}{request.error && <p role="alert">{request.error}</p>}{result && <div role="status"><p>{result.state ? readable(result.state) : 'Authorized context'} - {readable(result.evidence_state)}</p><p>Provider availability: {readable(result.provider_state)}. Interpretation is non-authoritative.</p>{result.state === 'provider_unavailable' && <p>No provider explanation is available. Recorded evidence remains separate.</p>}{validAnswer && <><p>{result.answer.summary}</p><p>Request-local citations: {result.answer.citations.join(', ') || 'No cited sources'}</p></>}{result.answer && !validAnswer && <p>Explanation withheld because its citations do not match this evidence request.</p>}</div>}
    {context && <><p>Context as of {formatDate(context.as_of)}. Window: {formatDate(context.window?.start)} to {formatDate(context.window?.end_exclusive)}.</p>{Object.entries(context.availability || {}).map(([topic, data]) => <section key={topic}><h4>{readable(topic)}</h4><EvidenceAvailability data={data} /></section>)}{!sources.length && <p>No available evidence in this request. Missing records do not establish normal health.</p>}{sources.map(source => <details className="clinical-card" key={source.source_id}><summary>{source.source_id}: {readable(source.module)} - version {source.record_version ?? 'Not recorded'}</summary><p>Source provenance: {readable(source.module)}. Verification and timestamps below describe the recorded source, not an AI clinical assessment.</p><Facts value={source.data} /></details>)}{[...(context.limitations || []), ...(result.limitations || [])].map((text,i) => <p key={i}>{text}</p>)}</>}
  </section>;
}
