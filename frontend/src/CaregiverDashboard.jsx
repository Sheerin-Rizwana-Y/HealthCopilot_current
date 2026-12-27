import PatientOverview from './PatientOverview.jsx';

export default function CaregiverDashboard(props) {
  if (props.user?.role !== 'caregiver') return null;
  return <PatientOverview {...props} />;
}
