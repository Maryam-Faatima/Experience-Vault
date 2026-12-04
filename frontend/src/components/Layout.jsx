import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext.jsx'
import StatusBanner from './StatusBanner.jsx'

const STEPS = [
  ['/', 'Home', null],
  ['/import', 'Import', '1'],
  ['/vault', 'Review', '2'],
  ['/tailor', 'Create a CV', '3'],
  ['/github', 'GitHub profile', '4'],
  ['/publish', 'Other platforms', '5'],
]
const MORE = [
  ['/overview', 'Your vault'],
  ['/profile', 'My details'],
  ['/assistant', 'Ask your vault'],
  ['/usage', 'Usage and activity'],
]

export function Brand() {
  return (
    <span className="brand">
      <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden>
        <circle cx="9" cy="21" r="3.2" fill="var(--violet)" />
        <circle cx="16" cy="11" r="3.2" fill="var(--mint)" />
        <circle cx="24" cy="18" r="3.2" fill="var(--orange)" />
        <path d="M9 21 16 11 24 18" stroke="var(--text)" strokeWidth="1.6" fill="none" />
      </svg>
      Experience Vault
    </span>
  )
}

export default function Layout() {
  const { user, logout } = useAuth()
  const nav = useNavigate()
  return (
    <div className="shell">
      <header className="topbar">
        <Brand />
        <div className="topbar-actions">
          <button className="btn btn-outline" onClick={() => nav('/profile')}>My details</button>
          <button className="btn btn-primary" onClick={() => nav('/tailor')}>Create a CV</button>
        </div>
      </header>
      <aside className="sidebar">
        <nav aria-label="Main">
          {STEPS.map(([to, label, num]) => (
            <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
              {num && <span className="nav-num" aria-hidden>{num}</span>}{label}
            </NavLink>
          ))}
          <div className="nav-group">More</div>
          {MORE.map(([to, label]) => (
            <NavLink key={to} to={to} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>{label}</NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <span className="who">{user?.name || user?.email}</span>
          <button className="btn btn-ghost" onClick={() => logout()}>Log out</button>
        </div>
      </aside>
      <main className="main">
        <StatusBanner />
        <Outlet />
      </main>
    </div>
  )
}
