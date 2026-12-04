import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { AlertTriangle, ArrowUp, Check, ChevronDown, ClipboardPaste, FileText, FileUp, Plus, ShieldAlert, SpellCheck, X,
  type LucideIcon } from 'lucide-react'
import { api, ApiError, waitForDocument, type Conversation, type Message, type PromptCheck, type RunInfo } from '../lib/api'
import { useApp } from '../lib/app-context'
import { agentMeta, TASK_LABELS } from '../lib/agents'
import { useI18n, type Key } from '../lib/i18n'
import { useRunEvents, type LiveRun } from '../lib/runs'
import { AgentRelay } from '../components/AgentRelay'
import { BlockView } from '../components/Blocks'
import { PromptCorrectionCard } from '../components/PromptCorrection'
import { Alert, Button, Spinner, cx, formatDate } from '../components/ui'

/** Navigation state used by the demo scenarios, the document editor and the reports page to start a request. */
export interface WorkspaceNavState { prefill?: string; documentIds?: string[]; autoSend?: boolean }

const ACCEPT = '.pdf,.docx,.txt,.md,.markdown'

const SUGGESTIONS: Record<'fr' | 'en', { title: string; hint: string; prompt: string; needsDoc: boolean }[]> = {
  fr: [
    { title: 'Poser une question', hint: 'Qui a gagné la Coupe du monde 2018 ?', prompt: 'Qui a gagné la Coupe du monde 2018 ?', needsDoc: false },
    { title: 'Vérifier une affirmation', hint: 'Une erreur glissée exprès, corrigée et sourcée', prompt: 'L’OMS a déclaré la COVID-19 pandémie le 11 mars 2019, non ?', needsDoc: false },
    { title: 'Parler comme en 2008', hint: 'Le même texte, avec les mots de l’époque', prompt: 'Réécris comme en 2008 : Je fais une visio sur Zoom depuis mon smartphone, puis je poste un selfie sur les réseaux sociaux.', needsDoc: false },
    { title: 'Analyser un document', hint: 'Résumé, points clés, dates et chiffres', prompt: 'Résume ce document et identifie les informations les plus importantes.', needsDoc: true },
  ],
  en: [
    { title: 'Ask a question', hint: 'Who won the 2018 World Cup?', prompt: 'Who won the 2018 World Cup?', needsDoc: false },
    { title: 'Check a statement', hint: 'A deliberate mistake, corrected with its source', prompt: 'The WHO declared COVID-19 a pandemic on 11 March 2019, right?', needsDoc: false },
    { title: 'Talk like in 2008', hint: 'The same text, in the words of the time', prompt: 'Rewrite as in 2008: I am on a Zoom video call from my smartphone, then I post a selfie on social media.', needsDoc: false },
    { title: 'Analyse a document', hint: 'Summary, key points, dates and figures', prompt: 'Summarize this document and identify the most important information.', needsDoc: true },
  ],
}

export default function Chat() {
  const { conversationId } = useParams()
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const { t, lang } = useI18n()
  const fr = lang === 'fr'
  const { documents, refreshDocuments, refreshConversations } = useApp()

  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [selectedDocs, setSelectedDocs] = useState<string[]>([])
  const [text, setText] = useState('')
  const [checkEnabled, setCheckEnabled] = useState(true)
  const [checking, setChecking] = useState(false)
  const [pendingCheck, setPendingCheck] = useState<PromptCheck | null>(null)
  const [activeRunId, setActiveRunId] = useState<string | null>(params.get('run'))
  const [error, setError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(0)
  const [dragOver, setDragOver] = useState(false)
  const [pasteOpen, setPasteOpen] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const autoSent = useRef(false)
  const selectedRef = useRef<string[]>([])
  selectedRef.current = selectedDocs

  const loadConversation = useCallback(async (id: string) => {
    const conv = await api.conversation(id)
    setConversation(conv)
    return conv
  }, [])

  useEffect(() => {
    setError(null)
    if (!conversationId) {
      setConversation(null)
      setPendingCheck(null)
      if (!(location.state as WorkspaceNavState | null)?.documentIds) setSelectedDocs([])
      return
    }
    loadConversation(conversationId).then((conv) => {
      const lastUser = [...(conv.messages ?? [])].reverse().find((m) => m.role === 'user')
      if (lastUser && !(location.state as WorkspaceNavState | null)?.documentIds) setSelectedDocs(lastUser.document_ids)
    }).catch(() => navigate('/', { replace: true }))
  }, [conversationId, loadConversation, navigate]) // eslint-disable-line react-hooks/exhaustive-deps

  const live = useRunEvents(activeRunId, async () => {
    if (conversationId) await loadConversation(conversationId)
    refreshConversations()
    refreshDocuments()
    setActiveRunId(null)
    if (params.get('run')) { params.delete('run'); setParams(params, { replace: true }) }
  })
  const running = live?.status === 'processing'

  // Scroll only the conversation pane (scrollIntoView would also scroll the page shell).
  useEffect(() => {
    const el = scrollRef.current
    el?.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [conversation?.messages?.length, pendingCheck, live?.steps.length, running])

  // Auto-grow the input like a chat composer.
  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [text])

  // ---------------------------------------------------------------- sending
  const dispatch = useCallback(async (finalText: string, original: string | null, decision: string) => {
    setError(null)
    setPendingCheck(null)
    try {
      let convId = conversationId
      const isNew = !convId
      if (!convId) convId = (await api.createConversation(fr ? 'Nouvelle conversation' : 'New conversation')).id
      const res = await api.sendMessage(convId!, { text: finalText, original_text: original, prompt_decision: decision, document_ids: selectedRef.current })
      setActiveRunId(res.run_id)
      if (isNew) navigate(`/c/${convId}?run=${res.run_id}`, { replace: true })
      setConversation((c) => (c && c.id === convId ? { ...c, messages: [...(c.messages ?? []), res.message] }
        : { id: convId!, title: finalText, created_at: '', updated_at: '', messages: [res.message] }))
      setText('')
      refreshConversations()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    }
  }, [conversationId, fr, navigate, refreshConversations])

  const submit = useCallback(async (value?: string) => {
    const input = (value ?? text).trim()
    if (!input || checking || running) return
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
  }, [text, checking, running, checkEnabled, dispatch])

  // Demo scenarios / editor quick actions: prefill (and optionally send) once documents are ready.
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

  // "Enrich my sources" buttons in an answer: keep the question ready, then add the document.
  useEffect(() => {
    const onAction = (e: Event) => {
      const { action, question } = (e as CustomEvent<{ action: 'upload' | 'paste'; question: string }>).detail
      setText(question)
      if (action === 'upload') fileRef.current?.click()
      else setPasteOpen(true)
    }
    window.addEventListener('docagent:action', onAction)
    return () => window.removeEventListener('docagent:action', onAction)
  }, [])

  // ---------------------------------------------------------------- documents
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
  const toggleDoc = (id: string) => setSelectedDocs((s) => s.includes(id) ? s.filter((x) => x !== id) : [...s, id].slice(-5))

  const docById = useMemo(() => new Map(documents.map((d) => [d.id, d])), [documents])
  const docName = (id: string) => docById.get(id)?.title || docById.get(id)?.filename || id
  const messages = conversation?.messages ?? []
  const empty = messages.length === 0 && !pendingCheck && !running

  const composer = (
    <div className="w-full">
      <div className="rounded-[26px] border-2 border-line bg-card px-2.5 py-2 transition-colors focus-within:border-ink">
        {(selectedDocs.length > 0 || uploading > 0) && (
          <ul className="flex flex-wrap gap-1.5 px-1 pb-2" aria-label={t('ws.attach_hint')}>
            {selectedDocs.map((id) => {
              const d = docById.get(id)
              return (
                <li key={id} className="flex max-w-[240px] items-center gap-1.5 rounded-full border border-line bg-paper py-1 pl-2.5 pr-1 text-xs text-ink-2">
                  {d?.status === 'processing' ? <Spinner className="size-3.5" /> : d?.status === 'failed'
                    ? <AlertTriangle className="size-3.5 text-conflict" /> : <FileText className="size-3.5 text-accent" />}
                  <Link to={`/documents/${id}`} className="truncate hover:underline" title={fr ? 'Ouvrir le document' : 'Open the document'}>{docName(id)}</Link>
                  {d && d.injection_flags.length > 0 && <span title={t('ed.injection')}><ShieldAlert className="size-3.5 text-conflict" /></span>}
                  <button type="button" onClick={() => toggleDoc(id)} className="rounded-full p-0.5 text-muted hover:bg-paper-2 hover:text-ink"
                    aria-label={`${fr ? 'Retirer' : 'Remove'} ${docName(id)}`}><X className="size-3.5" /></button>
                </li>
              )
            })}
            {uploading > 0 && <li className="flex items-center gap-1.5 rounded-full border border-line bg-paper px-2.5 py-1 text-xs text-muted"><Spinner className="size-3.5" />{t('ws.processing')}</li>}
          </ul>
        )}
        <div className="flex items-end gap-1.5">
          <PlusMenu
            onUpload={() => fileRef.current?.click()} onPaste={() => setPasteOpen(true)}
            docs={documents.filter((d) => d.status === 'ready').slice(0, 6)} selected={selectedDocs} toggleDoc={toggleDoc}
            check={checkEnabled} setCheck={setCheckEnabled} />
          <textarea ref={inputRef} value={text} rows={1} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }}
            placeholder={fr ? 'Demandez à DocAgent…' : 'Ask DocAgent…'} aria-label={t('ws.placeholder')}
            className="max-h-[200px] min-h-9 flex-1 resize-none bg-transparent px-1.5 py-1.5 text-[15px] leading-6 text-ink placeholder:text-muted focus:outline-none focus-visible:outline-none" />
          <button type="button" onClick={() => submit()} disabled={!text.trim() || checking || running} aria-label={t('ws.send')} title={t('ws.send')}
            className="flex size-9 shrink-0 items-center justify-center rounded-full bg-ink text-paper transition-opacity hover:opacity-85 disabled:opacity-25">
            {checking || running ? <Spinner className="size-4" /> : <ArrowUp className="size-5" />}
          </button>
        </div>
      </div>
      <p className="mt-2 text-center text-[11px] text-muted">
        {fr ? 'Aucune modification n’est appliquée à vos documents sans votre validation. Les agents peuvent se tromper : vérifiez les sources.'
          : 'No change is applied to your documents without your approval. Agents can make mistakes: check the sources.'}
      </p>
    </div>
  )

  return (
    <div className="relative flex h-full min-h-0 flex-col" onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
      onDragLeave={(e) => { if (e.currentTarget === e.target) setDragOver(false) }} onDrop={onDrop}>
      <input ref={fileRef} type="file" multiple accept={ACCEPT} className="sr-only" tabIndex={-1} aria-hidden
        onChange={(e) => { if (e.target.files?.length) uploadFiles(e.target.files); e.target.value = '' }} />
      {dragOver && (
        <div className="pointer-events-none absolute inset-3 z-20 flex items-center justify-center rounded-[14px] border-2 border-dashed border-accent bg-accent-soft/90 text-accent-ink">
          <p className="flex items-center gap-2 font-semibold"><FileUp className="size-5" />{t('ws.drop')}</p>
        </div>
      )}

      {empty ? (
        <div className="scroll-thin flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto px-4 py-8">
          <div className="w-full max-w-3xl">
            <h1 className="mb-1 text-center text-2xl font-semibold tracking-tight text-ink md:text-3xl">{t('ws.empty.title')}</h1>
            <p className="mb-7 text-center text-sm text-muted">
              {fr ? 'Sept agents analysent, corrigent, vérifient et rédigent. Vous gardez la main sur chaque modification.'
                : 'Seven agents analyse, correct, verify and write. You stay in control of every change.'}
            </p>
            {composer}
            {error && <div className="mt-3"><Alert tone="error">{error}</Alert></div>}
            <ul className="mt-6 grid gap-2 sm:grid-cols-2">
              {SUGGESTIONS[lang].map((s) => (
                <li key={s.title}>
                  <button type="button" disabled={checking}
                    onClick={() => {
                      if (s.needsDoc && selectedDocs.length === 0) { setText(s.prompt); fileRef.current?.click() } else submit(s.prompt)
                    }}
                    className="w-full rounded-[14px] border-2 border-line bg-card px-4 py-3 text-left transition-colors hover:border-ink">
                    <span className="block text-sm font-medium text-ink">{s.title}</span>
                    <span className="block text-xs text-muted">{s.hint}{s.needsDoc && selectedDocs.length === 0 && (fr ? ' · choisir un fichier' : ' · choose a file')}</span>
                  </button>
                </li>
              ))}
            </ul>
            <p className="mt-5 text-center text-xs text-muted">
              <Link to="/scenarios" className="underline decoration-line-2 underline-offset-4 hover:text-ink">
                {fr ? 'Ou lancez l’un des six scénarios de démonstration' : 'Or launch one of the six demo scenarios'}
              </Link>
            </p>
          </div>
        </div>
      ) : (
        <>
          <div ref={scrollRef} className="scroll-thin min-h-0 flex-1 overflow-y-auto">
            <div className="mx-auto max-w-3xl space-y-8 px-4 py-8">
              {messages.map((m) => <MessageView key={m.id} m={m} docName={docName} />)}
              {running && live && <LiveTurn live={live} />}
              {pendingCheck && (
                <div className="pl-11">
                  <PromptCorrectionCard check={pendingCheck} onDecision={(value, decision) =>
                    dispatch(value, decision === 'rejected' ? null : pendingCheck.original, decision)} />
                </div>
              )}
              {error && <Alert tone="error">{error}</Alert>}
            </div>
          </div>
          <div className="mx-auto w-full max-w-3xl px-4 pb-3 pt-1">{composer}</div>
        </>
      )}

      {pasteOpen && <PasteDialog onClose={() => setPasteOpen(false)} onAdded={(id) => {
        setSelectedDocs((s) => [...s, id].slice(-5)); refreshDocuments(); waitForDocument(id).then(refreshDocuments)
      }} />}
    </div>
  )
}

// ------------------------------------------------------------------ pieces

function AssistantAvatar() {
  return (
    <span className="flex size-8 shrink-0 items-center justify-center rounded-full border-2 border-accent bg-accent-soft text-accent-ink" aria-hidden>
      <FileText className="size-4" />
    </span>
  )
}

function MessageView({ m, docName }: { m: Message; docName: (id: string) => string }) {
  const { t, lang } = useI18n()
  const fr = lang === 'fr'
  if (m.role === 'user') {
    return (
      <div className="animate-fade-up flex flex-col items-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-3xl border border-line bg-card px-4 py-2.5 text-[15px] text-ink">{m.content}</div>
        {(m.document_ids.length > 0 || m.original_text || m.prompt_decision === 'rejected') && (
          <div className="mt-1.5 flex max-w-[85%] flex-wrap justify-end gap-x-3 gap-y-1 text-[11px] text-muted">
            {m.document_ids.map((id) => (
              <Link key={id} to={`/documents/${id}`} className="inline-flex items-center gap-1 hover:text-ink"><FileText className="size-3" />{docName(id)}</Link>
            ))}
            {m.original_text && <span title={m.original_text}>{t('ws.corrected_from')} <span className="line-through">{m.original_text.slice(0, 60)}</span></span>}
            {m.prompt_decision === 'rejected' && <span>{t('ws.kept_original')}</span>}
          </div>
        )}
      </div>
    )
  }
  const blocks = m.blocks.filter((b) => b.type !== 'report_brief')
  return (
    <div className="animate-fade-up flex gap-3">
      <AssistantAvatar />
      <div className="min-w-0 flex-1 space-y-3 pt-0.5">
        {blocks.map((b, i) => <BlockView key={i} block={b} />)}
        <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
          {m.run_id && <AgentTrace runId={m.run_id} />}
          {m.is_mock && <span className="rounded-full border border-pending/50 bg-pending-soft px-2 py-0.5 text-pending-ink">{t('mode.demo.short')}</span>}
          <span>{formatDate(m.created_at, lang, true)}</span>
          {!m.run_id && blocks.length === 0 && <span>{fr ? 'Réponse vide' : 'Empty answer'}</span>}
        </div>
      </div>
    </div>
  )
}

/** Collapsed by default: the full agent pipeline of the run behind an answer, loaded from the backend on demand. */
function AgentTrace({ runId }: { runId: string }) {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const [open, setOpen] = useState(false)
  const [run, setRun] = useState<RunInfo | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    if (open && !run && !failed) api.run(runId).then(setRun).catch(() => setFailed(true))
  }, [open, run, failed, runId])
  const seconds = run?.result?.duration_ms !== undefined ? ` · ${(run.result.duration_ms / 1000).toFixed(1)} s` : ''
  return (
    <div className="contents">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5 text-ink-3 hover:border-ink hover:text-ink">
        {fr ? 'Travail des agents' : 'Agent work'}{run ? ` · ${run.steps.length} ${fr ? 'étapes' : 'steps'}${seconds}` : ''}
        <ChevronDown className={cx('size-3 transition-transform', open && 'rotate-180')} />
      </button>
      {open && (
        <div className="basis-full rounded-[14px] border border-line bg-card p-4">
          {run ? <AgentRelay steps={run.steps} status={run.status} intent={run.intent} request={run.request} />
            : failed ? <p className="text-xs text-conflict">{fr ? 'Historique indisponible.' : 'History unavailable.'}</p>
            : <Spinner />}
        </div>
      )}
    </div>
  )
}

/** The answer being produced. Every status shown comes from the backend run events. */
function LiveTurn({ live }: { live: LiveRun }) {
  const { t, lang } = useI18n()
  const current = live.steps.find((s) => s.status === 'processing')
  const label = current
    ? `${agentMeta(current.agent).name[lang]} — ${(TASK_LABELS[`${current.agent}.${current.task}`] ?? { fr: current.label, en: current.label })[lang]}`
    : t('ws.running')
  return (
    <div className="animate-fade-up flex gap-3" aria-live="polite">
      <AssistantAvatar />
      <div className="min-w-0 pt-1.5">
        <p className="flex items-center gap-2 text-sm text-ink-2"><Spinner className="size-3.5" />{label}</p>
        {live.steps.length > 0 && (
          <ol className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Agents">
            {live.steps.map((s) => {
              const meta = agentMeta(s.agent)
              return (
                <li key={s.id} title={`${meta.name[lang]} · ${t(`status.${s.status}` as Key)}`}
                  className={cx('h-1.5 w-8 rounded-full', s.status === 'processing' && 'animate-pulse')}
                  style={{ background: s.status === 'waiting' ? 'var(--color-line)' : meta.color }} />
              )
            })}
          </ol>
        )}
      </div>
    </div>
  )
}

function MenuItem({ icon: Icon, onClick, children, checked }: { icon: LucideIcon; onClick: () => void; children: ReactNode; checked?: boolean }) {
  return (
    <button type="button" role={checked === undefined ? 'menuitem' : 'menuitemcheckbox'} aria-checked={checked} onClick={onClick}
      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-ink hover:bg-paper">
      <Icon className="size-4 shrink-0 text-ink-3" /><span className="min-w-0 flex-1">{children}</span>
    </button>
  )
}

/** The single "+" entry point: attach, paste, reuse a recent document, and the prompt-check preference. */
function PlusMenu({ onUpload, onPaste, docs, selected, toggleDoc, check, setCheck }: {
  onUpload: () => void; onPaste: () => void; docs: { id: string; title: string; filename: string }[]; selected: string[]
  toggleDoc: (id: string) => void; check: boolean; setCheck: (v: boolean) => void
}) {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false) }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open])
  return (
    <div ref={ref} className="relative">
      <button type="button" onClick={() => setOpen(!open)} aria-haspopup="menu" aria-expanded={open}
        title={fr ? 'Ajouter des documents et options' : 'Add documents and options'}
        className={cx('flex size-9 items-center justify-center rounded-full text-ink-2 hover:bg-paper', open && 'bg-paper')}>
        <Plus className={cx('size-5 transition-transform', open && 'rotate-45')} />
      </button>
      {open && (
        <div role="menu" className="shadow-pop absolute bottom-full left-0 z-30 mb-2 w-72 rounded-[14px] border border-line bg-card p-1.5">
          <MenuItem icon={FileUp} onClick={() => { setOpen(false); onUpload() }}>
            {fr ? 'Joindre un fichier' : 'Attach a file'}<span className="block text-[11px] text-muted">PDF, DOCX, TXT, Markdown</span>
          </MenuItem>
          <MenuItem icon={ClipboardPaste} onClick={() => { setOpen(false); onPaste() }}>{fr ? 'Coller un texte' : 'Paste text'}</MenuItem>
          {docs.length > 0 && (
            <>
              <div className="my-1 border-t border-line" />
              <p className="px-2.5 pb-0.5 pt-1 text-[11px] font-medium text-muted">{fr ? 'Documents récents' : 'Recent documents'}</p>
              {docs.map((d) => (
                <MenuItem key={d.id} icon={selected.includes(d.id) ? Check : FileText} checked={selected.includes(d.id)} onClick={() => toggleDoc(d.id)}>
                  <span className="block truncate">{d.title || d.filename}</span>
                </MenuItem>
              ))}
            </>
          )}
          <div className="my-1 border-t border-line" />
          <MenuItem icon={SpellCheck} checked={check} onClick={() => setCheck(!check)}>
            <span className="flex items-center justify-between gap-2">
              {fr ? 'Lexique de l’année' : 'Words of the year'}
              <span className={cx('relative h-5 w-9 shrink-0 rounded-full border-2 transition-colors', check ? 'border-ink bg-ink' : 'border-line-2 bg-paper')} aria-hidden>
                <span className={cx('absolute top-0.5 size-3 rounded-full transition-all', check ? 'left-[18px] bg-paper' : 'left-0.5 bg-line-2')} />
              </span>
            </span>
            <span className="block text-[11px] text-muted">{fr ? 'Propose le vocabulaire de l’année citée avant l’envoi' : 'Suggests the wording of the year you mention'}</span>
          </MenuItem>
        </div>
      )}
    </div>
  )
}

function PasteDialog({ onClose, onAdded }: { onClose: () => void; onAdded: (id: string) => void }) {
  const { t } = useI18n()
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" role="dialog" aria-modal="true" aria-label={t('ws.paste')}
      onKeyDown={(e) => { if (e.key === 'Escape') onClose() }}>
      <div className="shadow-pop w-full max-w-2xl rounded-[14px] border border-line bg-card p-5">
        <h2 className="mb-3 text-lg font-semibold">{t('ws.paste')}</h2>
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t('ws.paste.title')} autoFocus
          className="mb-2 w-full rounded-full border border-line bg-paper px-4 py-2 text-sm text-ink" />
        <textarea value={content} onChange={(e) => setContent(e.target.value)} placeholder={t('ws.paste.content')} rows={12}
          className="w-full rounded-[14px] border border-line bg-paper px-4 py-3 text-sm text-ink" />
        {error && <div className="mt-2"><Alert tone="error">{error}</Alert></div>}
        <div className="mt-3 flex justify-end gap-2">
          <Button variant="ghost" className="rounded-full" onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" className="rounded-full" disabled={!title.trim() || !content.trim() || busy} onClick={async () => {
            setBusy(true)
            setError(null)
            try { const d = await api.pasteText(title.trim(), content); onAdded(d.id); onClose() }
            catch (e) { setError(e instanceof ApiError ? e.message : String(e)) }
            finally { setBusy(false) }
          }}>{busy && <Spinner />}{t('ws.paste.add')}</Button>
        </div>
      </div>
    </div>
  )
}
