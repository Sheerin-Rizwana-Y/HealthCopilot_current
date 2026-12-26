import { useState } from 'react';
import { CommandForm, Field } from './ClinicalCommands.jsx';
import PatientOverview from './PatientOverview.jsx';
import { patientPath, readable } from './clinicalRead.js';
import { episodePayload } from './caregiver.js';
import { can } from './permissions.js';

const Choice = ({ label, name, options }) => <label>{label}<select name={name}>{options.map(v => <option key={v} value={v}>{readable(v)}</option>)}</select></label>;

export default function CaregiverDashboard(props) {
  const { patientId, token, user } = props;
  const [saved, setSaved] = useState(0);
  return <>
    {can(user.role, 'symptom') && <details className="panel"><summary>Report a symptom or pain</summary>
      <p>Record what you observed or were told. This is not a diagnosis. Say in the notes who reported it.</p>
      <CommandForm key={saved} token={token} path={patientPath(patientId, 'symptom-episodes')} build={episodePayload} onSaved={() => setSaved(n => n + 1)} label="Save report">
        <Choice label="Category" name="category" options={['pain', 'fever', 'cough', 'cold', 'seasonal_illness', 'general_discomfort', 'other']} />
        <Field label="Name (for example, knee pain)" name="name" required maxLength={100} />
        <Field label="Body location" name="body_location" maxLength={100} />
        <Choice label="Side" name="side" options={['not_applicable', 'left', 'right', 'both']} />
        <Choice label="Severity" name="severity" options={['mild', 'moderate', 'severe']} />
        <Choice label="Pattern" name="occurrence_pattern" options={['temporary', 'recurring', 'prolonged']} />
        <Field label="Started" name="onset_at" type="datetime-local" required />
        <Field label="Pain score 0-10 (only if reported)" name="pain_score" type="number" min="0" max="10" step="1" />
        <Field label="Pain characteristics" name="pain_characteristics" maxLength={500} />
        <Field label="Effect on mobility" name="mobility_impact" maxLength={500} />
        <Field label="Effect on sleep" name="sleep_impact" maxLength={500} />
        <Field label="Effect on daily activity" name="daily_activity_impact" maxLength={1000} />
        <Field label="Notes" name="notes" maxLength={2000} />
      </CommandForm></details>}
    <PatientOverview key={saved} {...props} initialSection={saved ? 'symptoms' : 'readings'} />
  </>;
}
