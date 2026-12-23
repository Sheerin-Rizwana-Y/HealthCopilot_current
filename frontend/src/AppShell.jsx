import { useEffect, useRef, useState } from 'react';
import { can } from './permissions.js';
import { navigationFor } from './navigation.js';
import './navigation.css';

function NavIcon({ name }) {
  const paths = {
    dashboard: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    symptoms: 'M3 12h4l3-7 4 14 3-7h4',
    reports: 'M5 3h10l4 4v14H5z M14 3v5h5 M8 12h8 M8 16h8',
    history: 'M5 5h14v16H5z M8 3h8v4H8z M8 12h8 M12 8v8',
    alerts: 'M12 3l10 18H2z M12 9v5 M12 17v1',
    users: 'M8 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M2 21v-3a6 6 0 0 1 12 0v3 M17 4a4 4 0 0 1 0 8 M18 15a5 5 0 0 1 4 5',
    profile: 'M12 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10 M3 22v-2a9 7 0 0 1 18 0v2',
    system: 'M3 4h18v13H3z M8 21h8 M12 17v4 M6 11h3l2-3 3 6 2-3h2',
    menu: 'M3 6h18 M3 12h18 M3 18h18',
    close: 'M5 5l14 14 M19 5L5 19',
    logout: 'M10 3H3v18h7 M8 12h13 M16 7l5 5-5 5',
    expand: 'M8 4l8 8-8 8',
  };
  return <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name] || paths.dashboard} /></svg>;
}

export default function AppShell({ user, tab, onNavigate, patients, patientId, onPatientChange, onLogout, children }) {
  const [expanded, setExpanded] = useState(() => { try { return localStorage.getItem('lifora_nav_expanded') === 'true'; } catch { return false; } });
  const [mobile, setMobile] = useState(() => window.matchMedia('(max-width: 760px)').matches);
  const [navOpen, setNavOpen] = useState(false);
  const toggleRef = useRef(null);
  const sidebarRef = useRef(null);
  const mainRef = useRef(null);
  const items = navigationFor(user.role);
  const roleName = user.role.replaceAll('_', ' ');
  useEffect(() => { setNavOpen(false); }, [tab]);
  useEffect(() => {
    const query = window.matchMedia('(max-width: 760px)');
    const change = () => { setMobile(query.matches); setNavOpen(false); };
    query.addEventListener('change', change);
    return () => query.removeEventListener('change', change);
  }, []);
  // Adapted from the friend's audited Escape/Tab/focus pattern; adds background inertness.
  useEffect(() => {
    if (!mobile || !navOpen) return;
    const main = mainRef.current;
    const previousOverflow = document.body.style.overflow;
    main.inert = true;
    document.body.style.overflow = 'hidden';
    const focusables = () => [...sidebarRef.current.querySelectorAll('button, select, a[href]')].filter((el) => !el.disabled && el.getClientRects().length);
    focusables()[0]?.focus();
    function onKeyDown(event) {
      if (event.key === 'Escape') { event.preventDefault(); setNavOpen(false); }
      if (event.key === 'Tab') {
        const items = focusables();
        const first = items[0], last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    }
    document.addEventListener('keydown', onKeyDown);
    return () => {
      main.inert = false;
      document.body.style.overflow = previousOverflow;
      document.removeEventListener('keydown', onKeyDown);
      toggleRef.current?.focus();
    };
  }, [mobile, navOpen]);
  const navigate = (id) => { onNavigate(id); setNavOpen(false); };
  function toggleExpanded() {
    setExpanded((value) => {
      try { localStorage.setItem('lifora_nav_expanded', String(!value)); } catch { /* UI preference is optional. */ }
      return !value;
    });
  }
  return <div className={'app-shell pr07-shell' + (expanded ? ' is-expanded' : '')}>
    <aside id="app-sidebar" className={'pr07-sidebar' + (navOpen ? ' is-open' : '')} ref={sidebarRef}
      role={mobile && navOpen ? 'dialog' : undefined} aria-modal={mobile && navOpen ? 'true' : undefined} aria-label="Workspace navigation">
      <div className="nav-brand">
        <img className="nav-logo-full" src="/lifora-logo.png" alt="LIFORA elderly care" />
        <img className="nav-logo-compact" src="/lifora-compact.png" alt="LIFORA" />
      </div>
      {mobile ? <button className="nav-control" onClick={() => setNavOpen(false)} aria-label="Close navigation"><NavIcon name="close" /><span>Close menu</span></button>
        : <button className="nav-control" onClick={toggleExpanded} aria-expanded={expanded} aria-controls="app-sidebar" aria-label={expanded ? 'Collapse navigation' : 'Expand navigation'} title={expanded ? 'Collapse navigation' : 'Expand navigation'}><NavIcon name={expanded ? 'menu' : 'expand'} /><span className="nav-label">{expanded ? 'Collapse menu' : 'Expand menu'}</span></button>}
      <nav aria-label="Primary navigation" className="pr07-nav">
        {items.map(({ id, label, icon }) => <button key={id} data-destination={id} className={'nav-item pr07-nav-item' + (tab === id ? ' active' : '')} aria-label={label} title={!expanded && !mobile ? label : undefined} aria-current={tab === id ? 'page' : undefined} onClick={() => navigate(id)}>
          <NavIcon name={icon} /><span className="nav-label">{label}</span>
        </button>)}
      </nav>
      <button className="nav-control nav-logout" onClick={() => { setNavOpen(false); onLogout(); }} aria-label="Sign out" title="Sign out"><NavIcon name="logout" /><span className="nav-label">Sign out</span></button>
    </aside>
    {mobile && navOpen && <div className="pr07-backdrop" onClick={() => setNavOpen(false)} aria-hidden="true" />}
    <main className="main-area pr07-main" ref={mainRef}>
      <header className="pr07-header">
        <div className="pr07-heading">
          <button type="button" className="mobile-menu" ref={toggleRef} aria-controls="app-sidebar" aria-expanded={navOpen} aria-label="Open navigation" onClick={() => setNavOpen(true)}><NavIcon name="menu" /></button>
          <img className="mobile-logo" src="/lifora-compact.png" alt="LIFORA" />
          <div><p className="workspace-role">{roleName} workspace</p><h1>{items.find((item) => item.id === tab)?.label || 'Workspace'}</h1></div>
        </div>
        <div className="header-account"><span className="header-name">{user.full_name || 'Your account'}</span><button className="header-profile" onClick={() => navigate('security')} aria-label="Open your profile"><NavIcon name="profile" /><span>Profile</span></button><button className="header-logout" onClick={onLogout} aria-label="Sign out"><NavIcon name="logout" /></button></div>
      </header>
      {can(user.role, 'selectPatient') && <div className="pr07-patient-select"><label htmlFor="patient-select">{user.role === 'family_member' ? 'Linked patient' : 'Assigned patient'}</label><select id="patient-select" value={patientId} onChange={(e) => { setNavOpen(false); onPatientChange(e.target.value); }}><option value="">Choose an authorized patient</option>{patients.map((patient) => <option key={patient.patient_id} value={patient.patient_id}>{patient.display_name}</option>)}</select></div>}
      {children}
    </main>
  </div>;
}
