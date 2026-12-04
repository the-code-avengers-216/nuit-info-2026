import { ChevronDown, CornerDownRight, User } from 'lucide-react'
import { useState } from 'react'
import type { StepInfo } from '../lib/api'
import { agentMeta, INTENT_LABELS, TASK_LABELS } from '../lib/agents'
import { useI18n } from '../lib/i18n'
import { ModeTag, StatusPill, cx } from './ui'

function duration(s: StepInfo): string | null {
  if (!s.started_at || !s.finished_at) return null
  const ms = new Date(s.finished_at).getTime() - new Date(s.started_at).getTime()
  return ms < 1000 ? `${Math.max(ms, 1)} ms` : `${(ms / 1000).toFixed(1)} s`
}

/** Vertical pipeline of the agents involved in one run. Statuses come only from backend events. */
export function AgentRelay({ steps, intent, request, compact = false, status }:
  { steps: StepInfo[]; intent?: string | null; request?: string; compact?: boolean; status?: string }) {
  const { lang } = useI18n()
  const [open, setOpen] = useState<string | null>(null)
  return (
    <ol className="relative space-y-0" aria-label="Agent pipeline">
      {request !== undefined && (
        <li className="relative flex gap-3 pb-3">
          <span className="z-10 flex size-8 shrink-0 items-center justify-center rounded-full border border-line bg-paper text-ink-3"><User className="size-4" /></span>
          <div className="min-w-0 pt-1">
            <p className="text-xs font-semibold text-ink-2">{lang === 'fr' ? 'Demande utilisateur' : 'User request'}</p>
            {!compact && <p className="line-clamp-2 text-xs text-muted">{request}</p>}
            {intent && <p className="mt-0.5 inline-flex items-center gap-1 text-[11px] text-muted"><CornerDownRight className="size-3" />
              {(INTENT_LABELS[intent] ?? { fr: intent, en: intent })[lang]}</p>}
          </div>
          <span className="absolute left-4 top-8 bottom-0 w-px bg-line" aria-hidden />
        </li>
      )}
      {steps.map((s, i) => {
        const meta = agentMeta(s.agent)
        const Icon = meta.icon
        const label = (TASK_LABELS[`${s.agent}.${s.task}`] ?? { fr: s.label, en: s.label })[lang]
        const expanded = open === s.id
        const last = i === steps.length - 1
        return (
          <li key={s.id} className="relative flex gap-3 pb-3 animate-fade-up">
            <span className={cx('z-10 flex size-8 shrink-0 items-center justify-center rounded-full border-2 bg-card transition-all',
              s.status === 'waiting' && 'opacity-45', s.status === 'processing' && 'animate-pulse-ring')}
              style={{ borderColor: meta.color, color: meta.color }}>
              <Icon className="size-4" />
            </span>
            {!last && <span className="absolute left-4 top-8 bottom-0 w-px" aria-hidden
              style={{ background: s.status === 'waiting' ? 'var(--color-line)' : meta.color, opacity: s.status === 'waiting' ? 1 : 0.35 }} />}
            <div className="min-w-0 flex-1">
              <button type="button" onClick={() => setOpen(expanded ? null : s.id)} className="flex w-full items-start justify-between gap-2 text-left">
                <span className="min-w-0">
                  <span className="block text-xs font-semibold text-ink" style={{ color: s.status === 'waiting' ? undefined : meta.color }}>{meta.name[lang]}</span>
                  <span className="block text-[11px] text-muted">{label}</span>
                </span>
                <span className="flex shrink-0 items-center gap-1">
                  <StatusPill status={s.status} />
                  {(s.summary || s.warnings?.length > 0 || s.error) && <ChevronDown className={cx('size-3.5 text-muted transition-transform', expanded && 'rotate-180')} />}
                </span>
              </button>
              {(s.mode || duration(s) || s.prompt_tokens > 0) && (
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-muted">
                  <ModeTag mode={s.mode} />
                  {duration(s) && <span className="font-mono">{duration(s)}</span>}
                  {s.prompt_tokens + s.completion_tokens > 0 && <span className="font-mono">{s.prompt_tokens + s.completion_tokens} tok</span>}
                </div>
              )}
              {expanded && (
                <div className="mt-1.5 space-y-1 rounded-lg bg-paper px-2 py-1.5 text-[11px] text-ink-3">
                  {s.summary && <p>{s.summary}</p>}
                  {s.error && <p className="text-conflict">{s.error}</p>}
                  {s.warnings?.map((w, j) => <p key={j} className="text-pending">⚠ {w}</p>)}
                </div>
              )}
            </div>
          </li>
        )
      })}
      {status && status !== 'processing' && steps.length > 0 && (
        <li className="flex items-center gap-3 pt-1">
          <span className={cx('flex size-8 items-center justify-center rounded-full text-xs font-bold text-white',
            status === 'failed' ? 'bg-conflict' : status === 'needs_review' ? 'bg-pending' : 'bg-verify')}>✓</span>
          <span className="text-xs font-semibold text-ink-2">{lang === 'fr' ? 'Résultat livré' : 'Result delivered'} — <StatusPill status={status} /></span>
        </li>
      )}
    </ol>
  )
}
