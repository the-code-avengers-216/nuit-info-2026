import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type AgentInfo, type RunInfo } from '../lib/api'
import { AGENTS, INTENT_LABELS } from '../lib/agents'
import { useI18n } from '../lib/i18n'
import { useRunEvents } from '../lib/runs'
import { AgentRelay } from '../components/AgentRelay'
import { Card, Chip, Empty, Eyebrow, StatusPill, cx, formatDate } from '../components/ui'

export default function Agents() {
  const { t, lang } = useI18n()
  const [params, setParams] = useSearchParams()
  const [catalog, setCatalog] = useState<AgentInfo[]>([])
  const [runs, setRuns] = useState<RunInfo[]>([])
  const [activity, setActivity] = useState<Record<string, { completed: number; needs_review: number; failed: number }>>({})
  const selectedId = params.get('run') ?? runs[0]?.id ?? null
  const selected = runs.find((r) => r.id === selectedId) ?? null
  const live = useRunEvents(selected?.status === 'processing' ? selected.id : null, () => load())

  const load = () => {
    api.runs(50).then(setRuns).catch(() => {})
    api.dashboard().then((d) => setActivity(d.agent_activity ?? {})).catch(() => {})
  }
  useEffect(() => {
    api.agents().then(setCatalog).catch(() => {})
    load()
    const id = window.setInterval(load, 5000)
    return () => window.clearInterval(id)
  }, [])

  const steps = live?.steps.length ? live.steps : selected?.steps ?? []
  const status = live?.steps.length ? live.status : selected?.status

  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 py-8">
        <Eyebrow>{t('nav.agents')}</Eyebrow>
        <h1 className="font-display text-3xl font-semibold">{t('ag.title')}</h1>
        <p className="mt-1 text-sm text-ink-3">{t('ag.sub')}</p>

        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {AGENTS.map((a) => {
            const info = catalog.find((c) => c.key === a.key)
            const act = activity[a.key]
            return (
              <Card key={a.key} className="p-4">
                <div className="flex items-center gap-2">
                  <span className="flex size-8 items-center justify-center rounded-full border-2" style={{ borderColor: a.color, color: a.color }}><a.icon className="size-4" /></span>
                  <p className="text-sm font-semibold" style={{ color: a.color }}>{a.name[lang]}</p>
                </div>
                <p className="mt-2 text-xs text-ink-3">{a.role?.[lang] ?? info?.role}</p>
                <p className="mt-2 flex gap-3 font-mono text-[11px] text-muted">
                  <span className="text-verify">{act?.completed ?? 0} ✓</span>
                  <span className="text-pending">{act?.needs_review ?? 0} ◎</span>
                  <span className="text-conflict">{act?.failed ?? 0} ✕</span>
                </p>
              </Card>
            )
          })}
        </div>

        <div className="mt-8 grid gap-6 lg:grid-cols-[1fr_380px]">
          <div>
            <Eyebrow className="mb-2">{t('ag.history')}</Eyebrow>
            {runs.length === 0 ? <Empty title={t('ag.empty')} /> : (
              <Card className="overflow-hidden">
                <table className="w-full text-sm">
                  <thead className="bg-paper-2 text-left text-[11px] uppercase tracking-wider text-muted">
                    <tr><th className="px-3 py-2">{t('ag.request')}</th><th className="px-3 py-2">Intent</th><th className="px-3 py-2">{t('ag.result')}</th><th className="px-3 py-2 text-right">ms</th><th className="px-3 py-2 text-right">{t('ag.tokens')}</th></tr>
                  </thead>
                  <tbody>
                    {runs.map((r) => (
                      <tr key={r.id} onClick={() => { params.set('run', r.id); setParams(params, { replace: true }) }}
                        className={cx('cursor-pointer border-t border-line hover:bg-paper', r.id === selectedId && 'bg-accent-soft/40')}>
                        <td className="max-w-[280px] px-3 py-2">
                          <p className="truncate text-ink-2">{r.request}</p>
                          <p className="text-[10px] text-muted">{formatDate(r.started_at, lang, true)} · {r.provider}{r.model ? ` / ${r.model}` : ''} {r.is_mock && <Chip className="ml-1 border-pending/40 bg-pending-soft text-pending">{t('mode.demo.short')}</Chip>}</p>
                        </td>
                        <td className="px-3 py-2 text-xs text-ink-3">{r.intent ? (INTENT_LABELS[r.intent]?.[lang] ?? r.intent) : '—'}</td>
                        <td className="px-3 py-2"><StatusPill status={r.status} /></td>
                        <td className="px-3 py-2 text-right font-mono text-xs">{r.result?.duration_ms ?? '—'}</td>
                        <td className="px-3 py-2 text-right font-mono text-xs">{r.prompt_tokens + r.completion_tokens}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
          </div>
          <div>
            <Eyebrow className="mb-2">Pipeline</Eyebrow>
            {selected ? (
              <Card className="p-4">
                <AgentRelay steps={steps} status={status} intent={selected.intent} request={selected.request} />
                {selected.error && <p className="mt-2 text-xs text-conflict">{selected.error}</p>}
                {selected.conversation_id && <Link to={`/workspace/${selected.conversation_id}`} className="mt-3 inline-block text-xs text-info underline">{t('common.open')} →</Link>}
              </Card>
            ) : <Empty title={t('ag.empty')} />}
          </div>
        </div>
      </div>
    </div>
  )
}
