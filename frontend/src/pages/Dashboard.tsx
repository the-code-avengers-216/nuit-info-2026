import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, BookOpenCheck, FileText, FileUp, MessageSquarePlus, Play, ScrollText, Sparkles } from 'lucide-react'
import { api, ApiError, type DocSummary, type RunInfo, type Scenario } from '../lib/api'
import { AGENTS, INTENT_LABELS } from '../lib/agents'
import { useApp } from '../lib/app-context'
import { useI18n } from '../lib/i18n'
import { Alert, Button, Card, Chip, Empty, Eyebrow, Spinner, Stat, StatusPill, cx, formatDate } from '../components/ui'
import type { WorkspaceNavState } from './Workspace'
import type { ReportsNavState } from './Reports'

interface DashboardData {
  stats: Record<string, number>
  recent_runs: RunInfo[]
  recent_documents: DocSummary[]
  recent_conversations: { id: string; title: string; updated_at: string }[]
  agent_activity: Record<string, { completed: number; needs_review: number; failed: number }>
}

export default function Dashboard() {
  const { t, lang } = useI18n()
  const { health, refreshDocuments } = useApp()
  const navigate = useNavigate()
  const [data, setData] = useState<DashboardData | null>(null)
  const [scenarios, setScenarios] = useState<Scenario[]>([])
  const [loading, setLoading] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.dashboard().then(setData).catch(() => {})
    api.scenarios().then(setScenarios).catch(() => {})
  }, [])

  const launch = async (s: Scenario) => {
    setLoading(s.id); setError(null)
    try {
      const res = await api.loadScenario(s.id)
      refreshDocuments()
      const documentIds = res.documents.map((d) => d.id)
      if (s.action === 'report') {
        const r = s.report?.[lang]
        const state: ReportsNavState = { documentIds, spec: { title: r?.title ?? s.title[lang], subject: s.prompt[lang], audience: r?.audience ?? '',
          length: r?.length ?? 'medium', style: r?.style ?? '', language: lang } }
        navigate('/reports', { state })
      } else {
        const state: WorkspaceNavState = { prefill: s.prompt[lang], documentIds, autoSend: true }
        navigate('/workspace', { state })
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally { setLoading(null) }
  }

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    setError(null)
    try {
      const doc = await api.upload(files[0])
      refreshDocuments()
      navigate(`/documents/${doc.id}`)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    }
  }

  const st = data?.stats
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 py-8">
        {/* hero */}
        <section className="grain relative overflow-hidden rounded-3xl border border-line bg-card px-8 py-10">
          <div className="relative z-10 max-w-2xl">
            <Eyebrow>DocAgent · Quicky Prime</Eyebrow>
            <h1 className="mt-2 font-display text-4xl font-semibold leading-tight text-ink md:text-5xl">{t('dash.hello')}</h1>
            <p className="mt-3 text-base text-ink-3">{t('dash.sub')}</p>
            <div className="mt-6 flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => navigate('/workspace')}><MessageSquarePlus className="size-4" />{t('dash.new_conv')}</Button>
              <Button variant="outline" onClick={() => fileRef.current?.click()}><FileUp className="size-4" />{t('dash.upload')}</Button>
              <input ref={fileRef} type="file" accept=".pdf,.docx,.txt,.md,.markdown" className="sr-only" onChange={(e) => upload(e.target.files)} />
              <Button variant="outline" onClick={() => navigate('/reports')}><ScrollText className="size-4" />{t('dash.report')}</Button>
              <Button variant="ghost" onClick={() => navigate('/knowledge')}><BookOpenCheck className="size-4" />{t('dash.explore')}</Button>
            </div>
          </div>
          {/* agent constellation */}
          <div className="pointer-events-none absolute -right-6 top-1/2 hidden -translate-y-1/2 lg:block" aria-hidden>
            <div className="relative size-72">
              {AGENTS.map((a, i) => {
                const angle = (i / AGENTS.length) * Math.PI * 2 - Math.PI / 2
                const r = i === 0 ? 0 : 110
                const x = 144 + Math.cos(angle) * r - 22, y = 144 + Math.sin(angle) * r - 22
                return (
                  <span key={a.key} className="absolute flex size-11 items-center justify-center rounded-full border-2 bg-card shadow-sm"
                    style={{ left: x, top: y, borderColor: a.color, color: a.color }}><a.icon className="size-5" /></span>
                )
              })}
              <span className="absolute inset-8 rounded-full border border-dashed border-line-2" />
            </div>
          </div>
        </section>

        {health?.llm.is_mock && (
          <div className="mt-4"><Alert>{t('mode.demo')} — {lang === 'fr'
            ? 'les agents utilisent des règles et heuristiques clairement signalées. Configurez GROQ_API_KEY pour activer le LLM.'
            : 'agents use clearly labelled rules and heuristics. Set GROQ_API_KEY to enable the LLM.'}</Alert></div>
        )}
        {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}

        {/* stats */}
        {st && (
          <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
            <Stat label={t('dash.stats.documents')} value={st.documents} />
            <Stat label={t('dash.stats.conversations')} value={st.conversations} />
            <Stat label={t('dash.stats.runs')} value={st.runs} />
            <Stat label={t('dash.stats.accepted')} value={st.changes_accepted} hint={`${st.changes_rejected} ${t('dash.stats.rejected')}`} />
            <Stat label={t('dash.stats.kb')} value={st.kb_records} />
            <Stat label={t('dash.stats.tokens')} value={(st.prompt_tokens + st.completion_tokens).toLocaleString()} hint={health?.llm.is_mock ? t('mode.demo.short') : health?.llm.model ?? ''} />
          </div>
        )}

        {/* scenarios */}
        <section className="mt-10">
          <div className="flex items-end justify-between gap-4">
            <div>
              <h2 className="font-display text-2xl font-semibold">{t('dash.scenarios')}</h2>
              <p className="text-sm text-ink-3">{t('dash.scenarios.sub')}</p>
            </div>
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {scenarios.map((s) => (
              <Card key={s.id} className="group flex flex-col p-5 transition hover:border-line-2 hover:shadow-md">
                <div className="flex items-center justify-between">
                  <span className="font-display text-3xl font-semibold text-line-2 group-hover:text-accent">{String(s.number).padStart(2, '0')}</span>
                  {s.file && <Chip className="border-line bg-paper font-mono text-muted">{s.file.format.toUpperCase()}</Chip>}
                </div>
                <h3 className="mt-2 font-semibold text-ink">{s.title[lang]}</h3>
                <p className="mt-1 flex-1 text-sm text-ink-3">{s.description[lang]}</p>
                <p className="mt-3 line-clamp-2 rounded-lg bg-paper px-2.5 py-1.5 text-xs italic text-ink-3">« {s.prompt[lang]} »</p>
                <Button className="mt-3 self-start" variant="primary" size="sm" disabled={loading !== null} onClick={() => launch(s)}>
                  {loading === s.id ? <Spinner className="size-3.5" /> : <Play className="size-3.5" />}{t('dash.run')}
                </Button>
              </Card>
            ))}
          </div>
        </section>

        {/* recent */}
        <div className="mt-10 grid gap-6 lg:grid-cols-3">
          <section>
            <Eyebrow className="mb-2">{t('dash.recent_docs')}</Eyebrow>
            {data?.recent_documents.length ? (
              <ul className="space-y-1.5">
                {data.recent_documents.map((d) => (
                  <li key={d.id}>
                    <Link to={`/documents/${d.id}`} className="flex items-center gap-3 rounded-lg border border-line bg-card px-3 py-2 hover:border-line-2">
                      <FileText className="size-4 shrink-0 text-ag-analysis" />
                      <span className="min-w-0 flex-1"><span className="block truncate text-sm text-ink-2">{d.title || d.filename}</span>
                        <span className="block text-[11px] text-muted">{d.kind.toUpperCase()} · v{d.version_count} · {formatDate(d.updated_at, lang, true)}</span></span>
                      {d.origin === 'generated' && <Sparkles className="size-3.5 text-ag-writing" />}
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <Empty title={t('dash.empty_docs')} />}
          </section>
          <section>
            <Eyebrow className="mb-2">{t('dash.recent_convs')}</Eyebrow>
            {data?.recent_conversations.length ? (
              <ul className="space-y-1.5">
                {data.recent_conversations.map((c) => (
                  <li key={c.id}>
                    <Link to={`/workspace/${c.id}`} className="flex items-center justify-between gap-2 rounded-lg border border-line bg-card px-3 py-2 hover:border-line-2">
                      <span className="truncate text-sm text-ink-2">{c.title}</span><ArrowRight className="size-3.5 shrink-0 text-muted" />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <Empty title={t('dash.empty_convs')} />}
          </section>
          <section>
            <Eyebrow className="mb-2">{t('dash.recent_runs')}</Eyebrow>
            {data?.recent_runs.length ? (
              <ul className="space-y-1.5">
                {data.recent_runs.map((r) => (
                  <li key={r.id}>
                    <Link to={`/agents?run=${r.id}`} className="block rounded-lg border border-line bg-card px-3 py-2 hover:border-line-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-medium text-ink-2">{r.intent ? INTENT_LABELS[r.intent]?.[lang] ?? r.intent : r.kind}</span>
                        <StatusPill status={r.status} />
                      </div>
                      <div className="mt-1 flex gap-1">
                        {r.steps.map((s) => {
                          const a = AGENTS.find((x) => x.key === s.agent)
                          return <span key={s.id} title={`${a?.name[lang]} · ${s.status}`} className={cx('h-1.5 flex-1 rounded-full', s.status === 'failed' && 'opacity-40')}
                            style={{ background: a?.color ?? 'var(--color-line)' }} />
                        })}
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <Empty title={t('ag.empty')} />}
          </section>
        </div>

        {/* agent activity */}
        <section className="mt-10">
          <Eyebrow className="mb-2">{t('dash.activity')}</Eyebrow>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-7">
            {AGENTS.map((a) => {
              const act = data?.agent_activity[a.key]
              const total = (act?.completed ?? 0) + (act?.needs_review ?? 0) + (act?.failed ?? 0)
              return (
                <Link to="/agents" key={a.key} className="rounded-xl border border-line bg-card p-3 hover:border-line-2">
                  <a.icon className="size-5" style={{ color: a.color }} />
                  <p className="mt-1.5 text-xs font-semibold leading-tight" style={{ color: a.color }}>{a.name[lang]}</p>
                  <p className="mt-1 font-display text-xl font-semibold">{total}</p>
                  <p className="font-mono text-[10px] text-muted">{act?.needs_review ?? 0} ◎ · {act?.failed ?? 0} ✕</p>
                </Link>
              )
            })}
          </div>
        </section>
      </div>
    </div>
  )
}
