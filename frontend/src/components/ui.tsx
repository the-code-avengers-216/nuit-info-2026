import { CheckCircle2, CircleDashed, CircleDot, Loader2, TriangleAlert, XCircle } from 'lucide-react'
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import type { DiffOp, StepStatus } from '../lib/api'
import { useI18n, type Key } from '../lib/i18n'

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

type Variant = 'primary' | 'ghost' | 'outline' | 'accept' | 'reject' | 'subtle'
export function Button({ variant = 'outline', size = 'md', className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' }) {
  const styles: Record<Variant, string> = {
    primary: 'bg-ink text-paper hover:bg-ink-2 border border-ink',
    ghost: 'text-ink-2 hover:bg-paper-2 border border-transparent',
    outline: 'bg-card text-ink border border-line hover:border-line-2 hover:bg-paper',
    accept: 'bg-verify text-paper border border-verify hover:brightness-110',
    reject: 'bg-card text-conflict border border-conflict/40 hover:bg-conflict-soft',
    subtle: 'bg-paper-2 text-ink-2 border border-line hover:bg-line/60',
  }
  return (
    <button
      {...rest}
      className={cx('inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors disabled:opacity-45 disabled:pointer-events-none cursor-pointer',
        size === 'sm' ? 'h-7 px-2.5 text-xs' : 'h-9 px-3.5 text-sm', styles[variant], className)}
    >{children}</button>
  )
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={cx('rounded-xl border border-line bg-card shadow-[0_1px_0_rgb(18_24_38/0.04)]', className)}>{children}</div>
}

export function Chip({ children, className, title }: { children: ReactNode; className?: string; title?: string }) {
  return <span title={title} className={cx('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-4 whitespace-nowrap', className)}>{children}</span>
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx('animate-spin', className ?? 'size-4')} aria-hidden />
}

export function Eyebrow({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cx('text-[11px] font-semibold uppercase tracking-[0.14em] text-muted', className)}>{children}</p>
}

export function StatusPill({ status }: { status: StepStatus | string }) {
  const { t } = useI18n()
  const map: Record<string, { cls: string; icon: ReactNode }> = {
    waiting: { cls: 'border-line text-muted bg-paper', icon: <CircleDashed className="size-3" /> },
    processing: { cls: 'border-info/40 text-info bg-info-soft', icon: <Spinner className="size-3" /> },
    completed: { cls: 'border-verify/40 text-verify bg-verify-soft', icon: <CheckCircle2 className="size-3" /> },
    needs_review: { cls: 'border-pending/40 text-pending bg-pending-soft', icon: <CircleDot className="size-3" /> },
    failed: { cls: 'border-conflict/40 text-conflict bg-conflict-soft', icon: <XCircle className="size-3" /> },
  }
  const m = map[status] ?? map.waiting
  const key = `status.${status}` as Key
  return <Chip className={m.cls}>{m.icon}{t(key)}</Chip>
}

export function ModeTag({ mode }: { mode: string | null | undefined }) {
  const { t } = useI18n()
  if (!mode) return null
  const llm = mode.startsWith('llm')
  const fallback = mode === 'heuristic_fallback'
  return (
    <Chip className={cx('font-mono !text-[10px]', llm ? 'border-ag-writing/40 text-ag-writing bg-ai-soft' :
      fallback ? 'border-pending/40 text-pending bg-pending-soft' : 'border-line text-ink-3 bg-paper')}
      title={llm ? 'Produced with the configured LLM' : 'Produced without an LLM (rules / heuristics)'}>
      {t(`mode.${mode}` as Key)}
    </Chip>
  )
}

export function ProvenanceTag({ provenance }: { provenance: string }) {
  const { t } = useI18n()
  const styles: Record<string, string> = {
    document: 'border-ag-analysis/35 text-ag-analysis bg-info-soft',
    knowledge_base: 'border-ag-knowledge/35 text-ag-knowledge bg-verify-soft',
    ai_generated: 'border-ag-writing/35 text-ag-writing bg-ai-soft',
    template: 'border-line text-ink-3 bg-paper',
    verification: 'border-ag-consistency/35 text-ag-consistency bg-conflict-soft',
    user: 'border-line text-ink-2 bg-paper',
    system: 'border-line text-muted bg-paper',
  }
  return <Chip className={styles[provenance] ?? styles.system}>{t(`prov.${provenance}` as Key)}</Chip>
}

export function VerificationTag({ status }: { status: string | null | undefined }) {
  const { t } = useI18n()
  if (!status) return null
  const styles: Record<string, string> = {
    verified_kb: 'border-verify/40 text-verify bg-verify-soft',
    contradicted_kb: 'border-conflict/40 text-conflict bg-conflict-soft',
    unsupported: 'border-pending/40 text-pending bg-pending-soft',
    needs_review: 'border-pending/40 text-pending bg-pending-soft',
    insufficient_info: 'border-line text-muted bg-paper',
  }
  return <Chip className={styles[status] ?? styles.insufficient_info}>{t(`vs.${status}` as Key)}</Chip>
}

export function DiffText({ ops, className }: { ops: DiffOp[]; className?: string }) {
  return (
    <span className={cx('whitespace-pre-wrap', className)}>
      {ops.map((op, i) => op.op === 'equal' ? <span key={i}>{op.text}</span>
        : op.op === 'insert' ? <ins key={i} className="tc">{op.text}</ins> : <del key={i} className="tc">{op.text}</del>)}
    </span>
  )
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center text-muted">
      {icon}
      <p className="font-display text-lg text-ink-2">{title}</p>
      {children && <div className="max-w-md text-sm">{children}</div>}
    </div>
  )
}

export function Alert({ tone = 'warn', children }: { tone?: 'warn' | 'error' | 'info'; children: ReactNode }) {
  const cls = tone === 'error' ? 'border-conflict/40 bg-conflict-soft text-conflict-ink'
    : tone === 'info' ? 'border-info/30 bg-info-soft text-info' : 'border-pending/40 bg-pending-soft text-pending-ink'
  return <div className={cx('flex items-start gap-2 rounded-lg border px-3 py-2 text-sm', cls)}><TriangleAlert className="mt-0.5 size-4 shrink-0" />{children}</div>
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-card px-4 py-3">
      <p className="text-xs text-muted">{label}</p>
      <p className="font-display text-2xl font-semibold tabular-nums text-ink">{value}</p>
      {hint && <p className="text-[11px] text-muted">{hint}</p>}
    </div>
  )
}

export function formatDate(iso: string | null | undefined, lang: string, withTime = false) {
  if (!iso) return '—'
  const d = new Date(iso)
  return d.toLocaleString(lang === 'fr' ? 'fr-FR' : 'en-GB', withTime
    ? { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' } : { day: '2-digit', month: 'short', year: 'numeric' })
}
