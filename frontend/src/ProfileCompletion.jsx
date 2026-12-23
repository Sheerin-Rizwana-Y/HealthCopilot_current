import { useEffect, useState } from 'react';
import { api } from './api.js';

export default function ProfileCompletion({ token, onOpen }) {
  const [missing, setMissing] = useState([]);
  useEffect(() => {
    let live = true;
    api('/profile', { token }).then((profile) => {
      if (!live) return;
      const fields = [['date_of_birth', 'date of birth (age is calculated automatically)'], ['gender', 'gender'], ['phone', 'phone'], ['address', 'address']];
      if (profile.role === 'doctor') fields.push(['hospital_clinic', 'hospital or clinic']);
      setMissing(fields.filter(([key]) => !profile[key]).map(([, label]) => label));
    }).catch(() => { /* Profile & settings retains its own error and retry controls. */ });
    return () => { live = false; };
  }, [token]);
  if (!missing.length) return null;
  return <section className="profile-notice" aria-label="Profile completion">
    <p>Complete your profile: {missing.join(', ')}. Each account holder manages their own details.</p>
    <button className="secondary" onClick={onOpen}>Complete my profile</button>
  </section>;
}
