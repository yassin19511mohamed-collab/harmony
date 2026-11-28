import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AppProvider, useApp } from './context/AppContext'
import { Layout } from './components/Layout'
import { Icon, Spinner } from './components/ui'
import { Setup } from './pages/Setup'
import { ProfileGate, UnlockScreen } from './pages/ProfileGate'
import { Dashboard } from './pages/Dashboard'
import { Rooms } from './pages/Rooms'
import { RoomDetail } from './pages/RoomDetail'
import { Onboarding } from './pages/Onboarding'
import { SessionFlow } from './pages/SessionFlow'
import { SessionReviewPage } from './pages/SessionReview'
import { ReportDetail, Reports } from './pages/Reports'
import { Memories } from './pages/Memories'
import { Settings } from './pages/Settings'
import { AcceptInvite, SignIn, SignUp } from './pages/Auth'

function Splash() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-sand">
      <div className="text-center">
        <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-mint-600 text-white">
          <Icon name="leaf" className="h-6 w-6" />
        </span>
        <Spinner className="mx-auto mt-4 h-5 w-5 text-mint-600" />
      </div>
    </div>
  )
}

function Shell() {
  const { ready, initialized, activeProfile, needsUnlock } = useApp()
  const location = useLocation()
  if (!ready) return <Splash />
  // Sign-in, sign-up and invitation links work before any space exists in this
  // browser, because an account can bring its space with it.
  if (location.pathname.startsWith('/signin')) return <SignIn />
  if (location.pathname.startsWith('/signup')) return <SignUp />
  if (location.pathname.startsWith('/invite/')) return <AcceptInvite />
  if (!initialized) return <Setup />
  if (location.pathname === '/new-profiles') return <Setup mode="add" />
  if (!activeProfile) return <ProfileGate />
  if (needsUnlock) return <UnlockScreen />

  return (
    <Layout>
      <Routes key={activeProfile.id}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/rooms" element={<Rooms />} />
        <Route path="/rooms/:roomId" element={<RoomDetail />} />
        <Route path="/rooms/:roomId/session/:sessionId" element={<SessionFlow />} />
        <Route path="/rooms/:roomId/session/:sessionId/review" element={<SessionReviewPage />} />
        <Route path="/onboarding" element={<Onboarding />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/reports/:reportId" element={<ReportDetail />} />
        <Route path="/memories" element={<Memories />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AppProvider>
        <Shell />
      </AppProvider>
    </BrowserRouter>
  )
}
