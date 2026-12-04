import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, type Conversation, type DocSummary, type Health } from './api'

interface AppState {
  health: Health | null
  offline: boolean
  refreshHealth: () => Promise<void>
  documents: DocSummary[]
  refreshDocuments: () => Promise<void>
  conversations: Conversation[]
  refreshConversations: () => Promise<void>
}

const Ctx = createContext<AppState | null>(null)

export function AppProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
  const [documents, setDocuments] = useState<DocSummary[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await api.health())
      setOffline(false)
    } catch {
      setOffline(true)
    }
  }, [])
  const refreshDocuments = useCallback(async () => {
    try { setDocuments(await api.documents()) } catch { /* offline handled by health */ }
  }, [])
  const refreshConversations = useCallback(async () => {
    try { setConversations(await api.conversations()) } catch { /* offline handled by health */ }
  }, [])

  useEffect(() => {
    refreshHealth()
    refreshDocuments()
    refreshConversations()
    // Embeddings load in the background on the server: refresh the retrieval status for a while.
    const id = window.setInterval(refreshHealth, 20000)
    return () => window.clearInterval(id)
  }, [refreshHealth, refreshDocuments, refreshConversations])

  return (
    <Ctx.Provider value={{ health, offline, refreshHealth, documents, refreshDocuments, conversations, refreshConversations }}>
      {children}
    </Ctx.Provider>
  )
}

export function useApp(): AppState {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('AppProvider missing')
  return ctx
}
