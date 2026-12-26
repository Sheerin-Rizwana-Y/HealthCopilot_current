import { useEffect, useState } from 'react';
import { api, formatDate } from './api.js';
import { recordedPoints, recordedRange, plotPoints, readable, recordedNumber } from './clinicalRead.js';
import './clinical.css';

// Route-local cancellation supplements PR07's session/patient generation checks.
export function useClinicalRead(path, token) {
  const [result, setResult] = useState({});
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!path || !token) return;
    let current = true;
    const controller = new AbortController();
    setResult({ path, token, revision, state: 'loading' });
    api(path, { token, signal: controller.signal }).then(data => {
      if (current) setResult({ path, token, revision, state: 'ready', data });
    }).catch(error => {
      if (current && error.name !== 'AbortError') setResult({ path, token, revision, state: 'error', status: error.status, message: error.status === 422 ? error.message : '' });
    });
    return () => { current = false; controller.abort(); };
  }, [path, token, revision]);
  // Never render old data even during the render before effect cleanup.
  const visible = result.path === path && result.token === token && result.revision === revision ? result : { state: 'loading' };
  return { ...visible, retry: () => setRevision(value => value + 1) };
}
export function ReadState({ resource, children, title = 'Information' }) {
  if (resource.state === 'loading') return <p role="status">Loading {title.toLowerCase()}...</p>;
  if (resource.state !== 'ready') return <div role="alert"><p>{title} {resource.status === 403 ? 'is not authorized.' : 'is unavailable. This does not indicate an absence of records.'}</p>{resource.message && <p>{resource.message}</p>}<button className="secondary" onClick={resource.retry}>Retry {title.toLowerCase()}</button></div>;
  return children(resource.data);
}
export function PageControls({ offset, setOffset, count, size = 20 }) {
  return <div className="clinical-pages"><button className="secondary" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - size))}>Previous page</button><span>Page {Math.floor(offset / size) + 1}</span><button className="secondary" disabled={count < size} onClick={() => setOffset(offset + size)}>Next page</button></div>;
}
export function Trend({ title, points, unit = '' }) {
  const range = recordedRange(points);
  return <section className="clinical-trend"><h4>{title}</h4>{!range ? <p>No recorded values in this view.</p> : <>
    <svg viewBox="0 0 320 110" role="img" aria-label={title + ': ' + points.length + ' recorded values. Exact values are in the table below.'}>
      <line x1="12" y1="100" x2="308" y2="100" stroke="currentColor" />
      {plotPoints(points).map((point, i) => <circle key={i} cx={point.x} cy={point.y} r="4" fill="currentColor"><title>{formatDate(point.at)}: {point.value} {unit}</title></circle>)}
    </svg><p>Recorded minimum {range.minimum} {unit} · maximum {range.maximum} {unit}</p>
    <details><summary>Recorded values ({points.length})</summary><div className="clinical-table"><table><caption>{title}: actual observations, without interpolation</caption><thead><tr><th scope="col">Recorded at</th><th scope="col">Value ({unit || 'score'})</th></tr></thead><tbody>{points.map((point, i) => <tr key={i}><td>{formatDate(point.at)}</td><td>{point.value}</td></tr>)}</tbody></table></div></details>
  </>}</section>;
}
const metrics = [['heart_rate_bpm', 'Heart rate', 'bpm'], ['spo2_percent', 'SpO₂', '%'], ['temperature_c', 'Temperature', '°C']];
export function Readings({ latest, rows }) {
  return <section className="panel clinical-readings"><h3>Recorded health readings</h3><p>Recorded information, not live sensor connectivity. Last record: {formatDate(latest?.recorded_at)}.</p>
    <div className="clinical-grid">{metrics.map(([field, label, unit]) => <article className="clinical-card" key={field}><h4>{label}</h4><strong>{recordedNumber(latest?.[field]) ? latest[field] + ' ' + unit : 'Unavailable'}</strong></article>)}
    <article className="clinical-card"><h4>Fall status</h4><strong>{latest?.fall_detected === true ? 'Fall recorded' : latest?.fall_detected === false ? 'No fall in this record' : 'Unavailable'}</strong></article></div>
    <p>Source: {readable(latest?.source)} · Signal quality: {readable(latest?.signal_quality)}</p>
    <h3>Recorded trends</h3><p>Up to the latest 30 records. Missing values are omitted, never interpreted as zero or normal. Points represent individual observations.</p>
    <div className="clinical-grid">{metrics.map(([field, label, unit]) => <Trend key={field} title={label} points={recordedPoints(rows, field)} unit={unit} />)}</div>
  </section>;
}
