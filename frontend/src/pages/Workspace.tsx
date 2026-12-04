import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { AlertTriangle, BookOpenCheck, ClipboardPaste, FileText, FileUp, MessageSquarePlus, PanelRightClose,
  PanelRightOpen, Paperclip, Send, ShieldAlert, Sparkles, Trash2, Wand2, X } from 'lucide-react'
import { api, ApiError, waitForDocument, type Block, type Conversation, type DocDetail, type Issue, type Message,
  type PromptCheck, type RunInfo } from '../lib/api'
import { useApp } from '../lib/app-context'
import { agentMeta, INTENT_LABELS } from '../lib/agents'
import { useI18n } from '../lib/i18n'
import { useRunEvents } from '../lib/runs'
import { AgentRelay } from '../components/AgentRelay'
import { BlockView, EventRow, IssueItem } from '../components/Blocks'
import { PromptCorrectionCard } from '../components/PromptCorrection'
import { Alert, Button, Chip, Empty, Spinner, StatusPill, cx, formatDate } from '../components/ui'

export interface WorkspaceNavState { prefill?: string; documentIds?: string[]; autoSend?: boolean }

const EXAMPLES = {
  fr: ['Résume ce document et identifie les informations les plus importantes.', 'Trouve les contradictions de dates ou de chiffres.',
    'Corrige les fautes d’orthographe et de grammaire.', 'Quelles sections manquent dans ce document ?',
    'Quels événements majeurs ont marqué l’IA entre 2016 et 2024 ?'],
  en: ['Summarize this document and identify the most important information.', 'Find contradictory dates or figures.',
    'Correct the spelling and grammar mistakes.', 'Which sections are missing in this document?',
    'What major events shaped AI between 2016 and 2024?'],
}

export default function Workspace() {
  const { conversationId } = useParams()
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const { t, lang } = useI18n()
  const { documents, refreshDocuments } = useApp()

  const [conversations, setConversations] = useState<Conversation[]>([])
  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [selectedDocs, setSelectedDocs] = useState<string[]>([])
  const [text, setText] = useState('')
  const [checkEnabled, setCheckEnabled] = useState(true)
  const [checking, setChecking] = useState(false)
  const [pendingCheck, setPendingCheck] = useState<PromptCheck | null>(null)
  const [activeRunId, setActiveRunId] = useState<string | null>(params.get('run'))
  const [lastRun, setLastRun] = useState<RunInfo | null>(null)
  const [panelOpen, setPanelOpen] = useState(true)
  const [panelTab, setPanelTab] = useState<'agents' | 'sources' | 'document' | 'issues'>('agents')
  const [error, setError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(0)
  const [dragOver, setDragOver] = useState(false)
  const [pasteOpen, setPasteOpen] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)
  const autoSent = useRef(false)
  const selectedRef = useRef<string[]>([])
  selectedRef.current = selectedDocs

  const loadConversations = useCallback(() => api.conversations().then(setConversations).catch(() => {}), [])
  const loadConversation = useCallback(async (id: string) => {
    const conv = await api.conversation(id)
    setConversation(conv)
    const lastAssistant = [...(conv.messages ?? [])].reverse().find((m) => m.role === 'assistant' && m.run_id)
    if (lastAssistant?.run_id) api.run(lastAssistant.run_id).then(setLastRun).catch(() => {})
    return conv
  }, [])

  useEffect(() => { loadConversations() }, [loadConversations])
  useEffect(() => {
    if (!conversationId) { setConversation(null); setLastRun(null); return }
    loadConversation(conversationId).then((conv) => {
      const lastUser = [...(conv.messages ?? [])].reverse().find((m) => m.role === 'user')
      if (lastUser && !(location.state as WorkspaceNavState | null)?.documentIds) setSelectedDocs(lastUser.document_ids)
    }).catch(() => navigate('/workspace', { replace: true }))
  }, [conversationId, loadConversation, navigate]) // eslint-disable-line react-hooks/exhaustive-deps

  const live = useRunEvents(activeRunId, async () => {
    if (conversationId) await loadConversation(conversationId)
    loadConversations()
    refreshDocuments()
    setActiveRunId(null)
    if (params.get('run')) { params.delete('run'); setParams(params, { replace: true }) }
  })

  // Scroll only the conversation pane (scrollIntoView would also scroll the page shell).
  useEffect(() => { const el = scrollRef.current; el?.scrollTo({ top: el.scrollHeight, behavior: 'smooth' }) }, [conversation?.messages?.length, pendingCheck, live?.steps.length])

  // ---------------------------------------------------------------- sending
  const dispatch = useCallback(async (finalText: string, original: string | null, decision: string) => {
    setError(null)
    setPendingCheck(null)
    try {
      let convId = conversationId
      const isNew = !convId
      if (!convId) {
        const conv = await api.createConversation(lang === 'fr' ? 'Nouvelle conversation' : 'New conversation')
        convId = conv.id
      }
      const res = await api.sendMessage(convId!, { text: finalText, original_text: original, prompt_decision: decision, document_ids: selectedRef.current })
      setActiveRunId(res.run_id)
      if (isNew) navigate(`/workspace/${convId}?run=${res.run_id}`, { replace: true })
      setPanelTab('agents')
      setConversation((c) => (c && c.id === convId ? { ...c, messages: [...(c.messages ?? []), res.message] }
        : { id: convId!, title: finalText, created_at: '', updated_at: '', messages: [res.message] }))
      setText('')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    }
  }, [conversationId, lang, navigate])

  const submit = useCallback(async (value?: string) => {
    const input = (value ?? text).trim()
    if (!input || checking || live?.status === 'processing') return
    if (!checkEnabled) return dispatch(input, null, 'none')
    setChecking(true)
    try {
      const res = await api.checkPrompt(input)
      if (res.needs_correction) { setPendingCheck(res); setText(input) } else await dispatch(input, null, 'none')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally {
      setChecking(false)
    }
  }, [text, checking, live?.status, checkEnabled, dispatch])

  // Demo launcher / quick actions: prefill (and optionally send) once documents are ready.
  useEffect(() => {
    const state = location.state as WorkspaceNavState | null
    if (!state || autoSent.current) return
    autoSent.current = true
    if (state.documentIds?.length) { setSelectedDocs(state.documentIds); selectedRef.current = state.documentIds }
    if (state.prefill) setText(state.prefill)
    if (state.autoSend && state.prefill) {
      ;(async () => {
        for (const id of state.documentIds ?? []) await waitForDocument(id)
        refreshDocuments()
        await submit(state.prefill)
      })()
    }
    navigate(location.pathname + location.search, { replace: true, state: null })
  }, [location.state]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---------------------------------------------------------------- uploads
  const uploadFiles = async (files: FileList | File[]) => {
    setError(null)
    for (const file of Array.from(files)) {
      setUploading((n) => n + 1)
      try {
        const doc = await api.upload(file)
        setSelectedDocs((s) => [...new Set([...s, doc.id])].slice(-5))
        refreshDocuments()
        waitForDocument(doc.id).then((d) => {
          refreshDocuments()
          if (d.status === 'failed') setError(`${d.filename} : ${d.error}`)
        })
      } catch (e) {
        setError(`${file.name} : ${e instanceof ApiError ? e.message : String(e)}`)
      } finally {
        setUploading((n) => n - 1)
      }
    }
  }
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDragOver(false); if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files) }

  const docById = useMemo(() => new Map(documents.map((d) => [d.id, d])), [documents])
  const messages = conversation?.messages ?? []
  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')
  const running = live?.status === 'processing'

  return (
    <div className="flex h-full min-h-0" onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
      onDragLeave={(e) => { if (e.currentTarget === e.target) setDragOver(false) }} onDrop={onDrop}>
      {/* ---------------- left: conversations & documents */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-line bg-paper-2/60 md:flex">
        <div className="p-3">
          <Button variant="primary" className="w-full" onClick={() => { setSelectedDocs([]); setConversation(null); navigate('/workspace') }}>
            <MessageSquarePlus className="size-4" />{t('dash.new_conv')}
          </Button>
        </div>
        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 pb-3">
          <p className="px-2 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">{t('ws.history')}</p>
          <ul className="space-y-0.5">
            {conversations.map((c) => (
              <li key={c.id} className="group flex items-center">
                <Link to={`/workspace/${c.id}`} className={cx('min-w-0 flex-1 truncate rounded-md px-2 py-1.5 text-sm',
                  c.id === conversationId ? 'bg-card font-medium text-ink shadow-sm' : 'text-ink-3 hover:bg-card/70')}>{c.title}</Link>
                <button className="invisible p-1 text-muted hover:text-conflict group-hover:visible" title={t('common.delete')}
                  onClick={async () => { await api.deleteConversation(c.id); loadConversations(); if (c.id === conversationId) navigate('/workspace') }}>
                  <Trash2 className="size-3.5" />
                </button>
              </li>
            ))}
            {conversations.length === 0 && <li className="px-2 text-xs text-muted">{t('dash.empty_convs')}</li>}
          </ul>
          <div className="flex items-center justify-between px-2 pb-1 pt-5">
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">{t('ws.documents')}</p>
            <div className="flex gap-1">
              <label className="cursor-pointer rounded p-1 text-ink-3 hover:bg-card" title={t('ws.upload')}>
                <FileUp className="size-4" />
                <input type="file" multiple accept=".pdf,.docx,.txt,.md,.markdown" className="sr-only" onChange={(e) => e.target.files && uploadFiles(e.target.files)} />
              </label>
              <button className="rounded p-1 text-ink-3 hover:bg-card" title={t('ws.paste')} onClick={() => setPasteOpen(true)}><ClipboardPaste className="size-4" /></button>
            </div>
          </div>
          <ul className="space-y-0.5">
            {documents.map((d) => {
              const on = selectedDocs.includes(d.id)
              return (
                <li key={d.id} className={cx('flex items-center gap-2 rounded-md px-2 py-1.5 text-sm', on ? 'bg-card shadow-sm' : 'hover:bg-card/70')}>
                  <input type="checkbox" checked={on} disabled={d.status !== 'ready'} aria-label={d.filename}
                    onChange={() => setSelectedDocs((s) => on ? s.filter((x) => x !== d.id) : [...s, d.id].slice(-5))} className="accent-[#121826]" />
                  <Link to={`/documents/${d.id}`} className="min-w-0 flex-1 truncate text-ink-2 hover:underline" title={d.title}>{d.title || d.filename}</Link>
                  {d.status === 'processing' && <Spinner className="size-3 text-info" />}
                  {d.status === 'failed' && <AlertTriangle className="size-3 text-conflict" />}
                  {d.injection_flags.length > 0 && <span title={t('ed.injection')}><ShieldAlert className="size-3 text-conflict" /></span>}
                  <span className="font-mono text-[10px] uppercase text-muted">{d.kind}</span>
                </li>
              )
            })}
          </ul>
          <Link to="/knowledge" className="mt-4 flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-ink-3 hover:bg-card/70"><BookOpenCheck className="size-4" />{t('nav.knowledge')}</Link>
          <Link to="/reports" className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-ink-3 hover:bg-card/70"><FileText className="size-4" />{t('nav.reports')}</Link>
        </div>
      </aside>

      {/* ---------------- center: conversation */}
      <section className="relative flex min-w-0 flex-1 flex-col">
        {dragOver && (
          <div className="pointer-events-none absolute inset-3 z-20 flex items-center justify-center rounded-2xl border-2 border-dashed border-accent bg-accent-soft/80 text-accent">
            <p className="flex items-center gap-2 font-semibold"><FileUp className="size-5" />{t('ws.drop')}</p>
          </div>
        )}
        <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3">
          <div className="min-w-0">
            <h1 className="truncate font-display text-lg font-semibold">{conversation?.title ?? t('nav.workspace')}</h1>
            {lastRun?.intent && <p className="text-xs text-muted">{(INTENT_LABELS[lastRun.intent] ?? { fr: '', en: '' })[lang]}</p>}
          </div>
          <Button variant="ghost" size="sm" onClick={() => setPanelOpen(!panelOpen)} title={t('ws.panel.toggle')} aria-pressed={panelOpen}>
            {panelOpen ? <PanelRightClose className="size-4" /> : <PanelRightOpen className="size-4" />}
          </Button>
        </header>

        <div ref={scrollRef} className="scroll-thin min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-6 px-5 py-6">
            {messages.length === 0 && !pendingCheck && (
              <div className="grain rounded-2xl border border-line bg-card/60 px-6 py-10 text-center">
                <Sparkles className="mx-auto mb-3 size-8 text-accent" />
                <h2 className="font-display text-2xl font-semibold">{t('ws.empty.title')}</h2>
                <p className="mx-auto mt-2 max-w-lg text-sm text-ink-3">{t('ws.empty.body')}</p>
                <p className="mt-6 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">{t('ws.suggestions')}</p>
                <div className="mt-2 flex flex-wrap justify-center gap-2">
                  {EXAMPLES[lang].map((ex) => (
                    <button key={ex} onClick={() => setText(ex)} className="rounded-full border border-line bg-card px-3 py-1.5 text-xs text-ink-2 hover:border-accent hover:text-accent">{ex}</button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m) => <MessageView key={m.id} m={m} docName={(id) => docById.get(id)?.title || docById.get(id)?.filename || id} />)}
            {running && live && (
              <div className="animate-fade-up rounded-xl border border-dashed border-line-2 bg-card/70 p-4">
                <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink-2"><Spinner />{t('ws.running')}</p>
                <div className="flex flex-wrap gap-2">
                  {live.steps.map((s) => {
                    const meta = agentMeta(s.agent)
                    return (
                      <span key={s.id} className={cx('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs',
                        s.status === 'waiting' ? 'border-line text-muted' : 'bg-card')} style={{ borderColor: s.status === 'waiting' ? undefined : meta.color, color: s.status === 'waiting' ? undefined : meta.color }}>
                        <meta.icon className="size-3.5" />{meta.name[lang]}
                        {s.status === 'processing' ? <Spinner className="size-3" /> : s.status !== 'waiting' && <span>✓</span>}
                      </span>
                    )
                  })}
                </div>
              </div>
            )}
            {pendingCheck && (
              <PromptCorrectionCard check={pendingCheck} onDecision={(value, decision) =>
                dispatch(value, decision === 'rejected' ? null : pendingCheck.original, decision)} />
            )}
            {error && <Alert tone="error">{error}</Alert>}
          </div>
        </div>

        {/* composer */}
        <div className="border-t border-line bg-paper px-5 py-3">
          <div className="mx-auto max-w-3xl">
            {(selectedDocs.length > 0 || uploading > 0) && (
              <div className="mb-2 flex flex-wrap items-center gap-1.5" aria-label={t('ws.attach_hint')}>
                <Paperclip className="size-3.5 text-muted" />
                {selectedDocs.map((id) => {
                  const d = docById.get(id)
                  return (
                    <Chip key={id} className="border-line bg-card text-ink-2">
                      {d?.status === 'processing' && <Spinner className="size-3" />}
                      {d?.status === 'failed' && <AlertTriangle className="size-3 text-conflict" />}
                      <span className="max-w-[180px] truncate">{d?.title || d?.filename || '…'}</span>
                      <button onClick={() => setSelectedDocs((s) => s.filter((x) => x !== id))} aria-label="remove"><X className="size-3" /></button>
                    </Chip>
                  )
                })}
                {uploading > 0 && <Chip className="border-info/30 bg-info-soft text-info"><Spinner className="size-3" />{t('ws.processing')}</Chip>}
              </div>
            )}
            <div className="flex items-end gap-2 rounded-2xl border border-line-2 bg-card p-2 shadow-sm focus-within:border-ink-3">
              <label className="cursor-pointer rounded-lg p-2 text-ink-3 hover:bg-paper" title={t('ws.upload')}>
                <FileUp className="size-5" />
                <input type="file" multiple accept=".pdf,.docx,.txt,.md,.markdown" className="sr-only" onChange={(e) => e.target.files && uploadFiles(e.target.files)} />
              </label>
              <textarea value={text} onChange={(e) => setText(e.target.value)} rows={Math.min(6, Math.max(2, text.split('\n').length))}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }}
                placeholder={t('ws.placeholder')} aria-label={t('ws.placeholder')}
                className="max-h-48 min-h-[40px] flex-1 resize-none bg-transparent px-1 py-2 text-[15px] placeholder:text-muted focus:outline-none" />
              <Button variant="primary" onClick={() => submit()} disabled={!text.trim() || checking || running} aria-label={t('ws.send')}>
                {checking ? <Spinner /> : <Send className="size-4" />}
              </Button>
            </div>
            <label className="mt-1.5 inline-flex cursor-pointer items-center gap-1.5 text-xs text-muted">
              <input type="checkbox" checked={checkEnabled} onChange={(e) => setCheckEnabled(e.target.checked)} className="accent-[#7a4bb7]" />
              <Wand2 className="size-3 text-ag-writing" />{t('ws.check_prompt')}
            </label>
          </div>
        </div>
      </section>

      {/* ---------------- right: contextual panel */}
      {panelOpen && (
        <ContextPanel tab={panelTab} setTab={setPanelTab} live={live} lastRun={lastRun} lastAssistant={lastAssistant} selectedDocs={selectedDocs} />
      )}

      {pasteOpen && <PasteDialog onClose={() => setPasteOpen(false)} onAdded={(id) => { setSelectedDocs((s) => [...s, id]); refreshDocuments(); waitForDocument(id).then(refreshDocuments) }} />}
    </div>
  )
}

function MessageView({ m, docName }: { m: Message; docName: (id: string) => string }) {
  const { t, lang } = useI18n()
  if (m.role === 'user') {
    const brief = m.blocks.find((b) => b.type === 'report_brief') as Extract<Block, { type: 'report_brief' }> | undefined
    return (
      <div className="animate-fade-up ml-auto max-w-[85%]">
        <div className="rounded-2xl rounded-br-md bg-ink px-4 py-3 text-[15px] text-paper">{m.content}</div>
        <div className="mt-1 flex flex-wrap justify-end gap-1.5 text-[11px] text-muted">
          {m.original_text && <span title={m.original_text}>{t('ws.corrected_from')} <em className="line-through decoration-conflict/50">{m.original_text.slice(0, 80)}</em></span>}
          {m.prompt_decision === 'rejected' && <span>{t('ws.kept_original')}</span>}
          {m.document_ids.map((id) => <span key={id} className="inline-flex items-center gap-1"><FileText className="size-3" />{docName(id)}</span>)}
          {brief && <span>{brief.spec.sections.length} sections · {brief.spec.length}</span>}
        </div>
      </div>
    )
  }
  return (
    <div className="animate-fade-up space-y-3">
      <div className="flex items-center gap-2 text-xs text-muted">
        <span className="flex size-6 items-center justify-center rounded-full bg-ink text-paper"><Sparkles className="size-3.5" /></span>
        <span className="font-semibold text-ink-2">DocAgent</span>
        {m.is_mock && <Chip className="border-pending/40 bg-pending-soft text-pending">{t('mode.demo.short')}</Chip>}
        <span>{formatDate(m.created_at, lang, true)}</span>
      </div>
      {m.blocks.map((b, i) => <BlockView key={i} block={b} />)}
    </div>
  )
}

function ContextPanel({ tab, setTab, live, lastRun, lastAssistant, selectedDocs }: {
  tab: 'agents' | 'sources' | 'document' | 'issues'; setTab: (t: 'agents' | 'sources' | 'document' | 'issues') => void
  live: ReturnType<typeof useRunEvents>; lastRun: RunInfo | null; lastAssistant?: Message; selectedDocs: string[]
}) {
  const { t, lang } = useI18n()
  const blocks = lastAssistant?.blocks ?? []
  const knowledge = blocks.find((b) => b.type === 'knowledge') as Extract<Block, { type: 'knowledge' }> | undefined
  const passages = blocks.find((b) => b.type === 'passages') as Extract<Block, { type: 'passages' }> | undefined
  const issues = (blocks.find((b) => b.type === 'issues') as Extract<Block, { type: 'issues' }> | undefined)?.items ?? []
  const problems = issues.filter((i: Issue) => i.status !== 'verified_kb')
  const steps = live?.steps.length ? live.steps : lastRun?.steps ?? []
  const status = live?.steps.length ? live.status : lastRun?.status
  const tabs = [
    { id: 'agents' as const, label: t('ws.panel.agents') },
    { id: 'sources' as const, label: t('ws.panel.sources'), n: (knowledge?.events.length ?? 0) + (passages?.items.length ?? 0) },
    { id: 'document' as const, label: t('ws.panel.document'), n: selectedDocs.length },
    { id: 'issues' as const, label: t('ws.panel.issues'), n: problems.length },
  ]
  return (
    <aside className="hidden w-[340px] shrink-0 flex-col border-l border-line bg-paper-2/40 lg:flex" aria-label={t('ws.panel.toggle')}>
      <div className="flex border-b border-line px-2" role="tablist">
        {tabs.map((x) => (
          <button key={x.id} role="tab" aria-selected={tab === x.id} onClick={() => setTab(x.id)}
            className={cx('flex-1 border-b-2 px-1 py-2.5 text-xs font-medium', tab === x.id ? 'border-accent text-ink' : 'border-transparent text-muted hover:text-ink-2')}>
            {x.label}{x.n ? <span className="ml-1 rounded-full bg-line px-1.5 font-mono text-[10px]">{x.n}</span> : null}
          </button>
        ))}
      </div>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto p-4">
        {tab === 'agents' && (steps.length ? (
          <>
            {(live?.steps.length ? live : lastRun) && (
              <div className="mb-4 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                {status && <StatusPill status={status} />}
                <span className="font-mono">{live?.steps.length ? live.provider : lastRun?.provider}</span>
                {(live?.durationMs ?? lastRun?.result?.duration_ms) !== undefined && <span className="font-mono">{((live?.durationMs ?? lastRun?.result?.duration_ms ?? 0) / 1000).toFixed(1)} s</span>}
              </div>
            )}
            <AgentRelay steps={steps} status={status} intent={live?.intent ?? lastRun?.intent} request={lastRun?.request ?? ''} />
          </>
        ) : <Empty title={lang === 'fr' ? 'Aucune exécution' : 'No run yet'}>{lang === 'fr' ? 'Envoyez une demande pour voir les agents collaborer en direct.' : 'Send a request to watch the agents collaborate live.'}</Empty>)}
        {tab === 'sources' && (
          <div className="space-y-4">
            {knowledge && <ul className="divide-y divide-line">{knowledge.events.map((e) => <EventRow key={e.id} e={e} />)}</ul>}
            {passages && passages.items.map((p) => (
              <div key={p.id} className="rounded-lg border border-line bg-card p-2.5 text-xs">
                <p className="mb-1 font-mono text-[10px] text-muted">[D:{p.id}] · {p.section}</p><p className="line-clamp-6 text-ink-2">{p.text}</p>
              </div>
            ))}
            {!knowledge && !passages && <Empty title={t('common.none')} />}
          </div>
        )}
        {tab === 'document' && <DocumentInfo ids={selectedDocs} />}
        {tab === 'issues' && (problems.length ? <ul className="space-y-2">{problems.map((i) => <IssueItem key={i.id} issue={i} />)}</ul> : <Empty title={t('common.none')} />)}
      </div>
    </aside>
  )
}

function DocumentInfo({ ids }: { ids: string[] }) {
  const { t, lang } = useI18n()
  const [docs, setDocs] = useState<DocDetail[]>([])
  useEffect(() => {
    Promise.all(ids.map((id) => api.document(id).catch(() => null))).then((d) => setDocs(d.filter(Boolean) as DocDetail[]))
  }, [ids])
  if (!ids.length) return <Empty title={lang === 'fr' ? 'Aucun document joint' : 'No attached document'} />
  return (
    <div className="space-y-4">
      {docs.map((d) => (
        <div key={d.id} className="rounded-xl border border-line bg-card p-3">
          <Link to={`/documents/${d.id}`} className="font-display text-base font-semibold hover:underline">{d.title}</Link>
          <p className="text-[11px] text-muted">{d.filename} · {d.kind.toUpperCase()} · v{d.current_version?.version_no}</p>
          <div className="mt-2 grid grid-cols-3 gap-2 text-center">
            {[[d.stats.words, t('common.words')], [d.stats.sections, t('common.sections')], [d.entities?.dates?.length ?? 0, 'dates']].map(([v, l]) => (
              <div key={String(l)} className="rounded-lg bg-paper py-1.5"><p className="font-mono text-sm font-semibold">{v ?? 0}</p><p className="text-[10px] text-muted">{l}</p></div>
            ))}
          </div>
          {d.injection_flags.length > 0 && <div className="mt-2"><Alert tone="error">{t('ed.injection')}</Alert></div>}
          <ol className="mt-2 space-y-0.5 border-l border-line pl-2 text-xs text-ink-3">
            {d.structure.filter((s) => s.level > 0).slice(0, 12).map((s) => <li key={s.id} style={{ paddingLeft: (s.level - 1) * 8 }} className="truncate">{s.title}</li>)}
          </ol>
          {d.expires_at && <p className="mt-2 text-[10px] text-muted">{lang === 'fr' ? 'Suppression automatique' : 'Auto-deletion'} : {formatDate(d.expires_at, lang, true)}</p>}
        </div>
      ))}
    </div>
  )
}

function PasteDialog({ onClose, onAdded }: { onClose: () => void; onAdded: (id: string) => void }) {
  const { t } = useI18n()
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" role="dialog" aria-modal="true" aria-label={t('ws.paste')}>
      <div className="w-full max-w-2xl rounded-2xl border border-line bg-card p-5 shadow-xl">
        <h2 className="mb-3 font-display text-xl font-semibold">{t('ws.paste')}</h2>
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t('ws.paste.title')} className="mb-2 w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm" />
        <textarea value={content} onChange={(e) => setContent(e.target.value)} placeholder={t('ws.paste.content')} rows={12} className="w-full rounded-lg border border-line bg-paper px-3 py-2 font-mono text-sm" />
        <div className="mt-3 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" disabled={!title.trim() || !content.trim() || busy} onClick={async () => {
            setBusy(true)
            try { const d = await api.pasteText(title.trim(), content); onAdded(d.id); onClose() } finally { setBusy(false) }
          }}>{busy && <Spinner />}{t('ws.paste.add')}</Button>
        </div>
      </div>
    </div>
  )
}
