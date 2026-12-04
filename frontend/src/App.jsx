import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './context/AuthContext.jsx'
import Layout from './components/Layout.jsx'
import ErrorNotice from './components/ErrorNotice.jsx'
import Login from './pages/Login.jsx'
import Signup from './pages/Signup.jsx'
import Overview from './pages/Overview.jsx'
import Import from './pages/Import.jsx'
import Vault from './pages/Vault.jsx'
import TailorCV from './pages/TailorCV.jsx'
import Assistant from './pages/Assistant.jsx'
import GithubSync from './pages/GithubSync.jsx'
import Publish from './pages/Publish.jsx'
import Usage from './pages/Usage.jsx'
import Profile from './pages/Profile.jsx'
import VaultSummary from './pages/VaultSummary.jsx'
import Landing from './pages/Landing.jsx'
import WakeNotice from './components/WakeNotice.jsx'

function Protected({ children }) {
  const { user, checking, bootError } = useAuth()
  const { pathname } = useLocation()
  if (checking) return <div className="boot">Checking your session</div>
  if (bootError) {
    return (
      <div className="boot">
        <div className="boot-card"><ErrorNotice error={bootError} onRetry={() => window.location.reload()} /></div>
      </div>
    )
  }
  if (!user) return pathname === '/' ? <Landing /> : <Navigate to="/login" replace />
  return children
}

export default function App() {
  return (
    <>
    <WakeNotice />
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route element={<Protected><Layout /></Protected>}>
        <Route index element={<Overview />} />
        <Route path="import" element={<Import />} />
        <Route path="vault" element={<Vault />} />
        <Route path="tailor" element={<TailorCV />} />
        <Route path="assistant" element={<Assistant />} />
        <Route path="github" element={<GithubSync />} />
        <Route path="publish" element={<Publish />} />
        <Route path="usage" element={<Usage />} />
        <Route path="overview" element={<VaultSummary />} />
        <Route path="profile" element={<Profile />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </>
  )
}
