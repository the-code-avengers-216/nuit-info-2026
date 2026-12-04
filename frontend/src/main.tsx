import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter, Route, Routes } from 'react-router-dom'
import '@fontsource-variable/inter'
import '@fontsource-variable/jetbrains-mono'
import './styles.css'
import { AppProvider, useApp } from './lib/app-context'
import { applyThemeFromUrl } from './lib/embed'
import { I18nProvider } from './lib/i18n'
import { OfflineScreen, Shell } from './components/Shell'
import { Spinner } from './components/ui'
import Chat from './pages/Chat'
import Dashboard from './pages/Dashboard'
import DocumentEditor from './pages/DocumentEditor'
import Knowledge from './pages/Knowledge'
import Resume from './pages/Resume'
import Reports from './pages/Reports'
import Agents from './pages/Agents'
import SettingsPage from './pages/Settings'

applyThemeFromUrl()

function Routed() {
  const { health, offline } = useApp()
  if (offline) return <OfflineScreen />
  if (!health) return <div className="flex h-full items-center justify-center text-muted"><Spinner className="size-6" /></div>
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Chat />} />
        <Route path="/c/:conversationId" element={<Chat />} />
        {/* former workspace URLs keep working */}
        <Route path="/workspace" element={<Chat />} />
        <Route path="/workspace/:conversationId" element={<Chat />} />
        <Route path="/scenarios" element={<Dashboard />} />
        <Route path="/documents/:docId" element={<DocumentEditor />} />
        <Route path="/knowledge" element={<Knowledge />} />
        <Route path="/resume" element={<Resume />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/agents" element={<Agents />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Chat />} />
      </Routes>
    </Shell>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <I18nProvider>
      <AppProvider>
        <HashRouter>
          <Routed />
        </HashRouter>
      </AppProvider>
    </I18nProvider>
  </StrictMode>,
)
