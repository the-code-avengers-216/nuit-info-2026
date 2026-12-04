import { useRef, useState } from 'react'
import { Check, FileUp, X } from 'lucide-react'
import { api, ApiError, type AcceptItem, type ImportProposal, type ImportResult } from '../lib/api'
import { CATEGORY_LABELS, KB_STATUS } from '../lib/agents'
import { useI18n } from '../lib/i18n'
import { Alert, Button, Chip, ModeTag, Spinner, cx } from './ui'

const VERDICT = {
  new: { fr: 'Nouveau', en: 'New', style: 'border-verify/40 bg-verify-soft text-verify' },
  already_in_kb: { fr: 'Déjà dans la base', en: 'Already in the base', style: 'border-line bg-paper text-muted' },
  incorrect: { fr: 'Information incorrecte', en: 'Incorrect information', style: 'border-conflict/40 bg-conflict-soft text-conflict-ink' },
  future_as_fact: { fr: 'Futur présenté comme réalisé', en: 'Future told as done', style: 'border-pending/50 bg-pending-soft text-pending-ink' },
} as const

type Choice = { action: 'accept' | 'discard'; useCorrection: boolean }

function finalItem(p: ImportProposal, c: Choice): AcceptItem {
  const fix = c.useCorrection && p.correction ? p.correction : {}
  return {
    title: fix.title ?? p.title, description: fix.description ?? p.description, date: fix.date ?? p.date,
    date_precision: fix.date_precision ?? p.date_precision, category: fix.category ?? p.category, scope: p.scope, status: fix.status ?? p.status,
  }
}

const shortDate = (d: string, precision: string) => (precision === 'year' ? d.slice(0, 4) : precision === 'month' ? d.slice(0, 7) : d)

/** Enrich the knowledge base from a document: extracted 2006–2046 achievements, checked, then accepted or discarded. */
export function KbImport({ onSaved }: { onSaved: () => void }) {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState<'analyse' | 'save' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [choices, setChoices] = useState<Record<string, Choice>>({})
  const [saved, setSaved] = useState<{ created: number; rejected: { title: string; reason: string }[] } | null>(null)

  async function analyse(file: File) {
    setBusy('analyse'); setError(null); setSaved(null); setResult(null)
    try {
      const res = await api.kbImport(file)
      setResult(res)
      setChoices(Object.fromEntries(res.proposals.map((p) => [p.pid, { action: p.default_action, useCorrection: true }])))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally { setBusy(null) }
  }

  async function save() {
    if (!result) return
    const items = result.proposals.filter((p) => choices[p.pid]?.action === 'accept').map((p) => finalItem(p, choices[p.pid]))
    setBusy('save'); setError(null)
    try {
      const res = await api.kbAccept(result.document, items)
      setSaved({ created: res.created.length, rejected: res.rejected })
      setResult(null)
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally { setBusy(null) }
  }

  const set = (pid: string, patch: Partial<Choice>) => setChoices((c) => ({ ...c, [pid]: { ...c[pid], ...patch } }))
  const accepted = result ? result.proposals.filter((p) => choices[p.pid]?.action === 'accept').length : 0

  return (
    <section className="mt-5 rounded-xl border-2 border-dashed border-line-2 bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-ink">{fr ? 'Enrichir la base avec un document' : 'Enrich the base from a document'}</h2>
          <p className="text-xs text-ink-3">
            {fr ? 'Seules les réalisations datées entre 2006 et 2046 sont retenues. Chacune est vérifiée avant que vous ne décidiez de l’intégrer.'
              : 'Only achievements dated 2006–2046 are kept. Each one is checked before you decide to add it.'}
          </p>
        </div>
        <input ref={input} type="file" accept=".pdf,.docx,.txt,.md" className="hidden"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) analyse(f); e.target.value = '' }} />
        <Button variant="primary" onClick={() => input.current?.click()} disabled={busy !== null}>
          {busy === 'analyse' ? <Spinner className="size-4" /> : <FileUp className="size-4" />}
          {busy === 'analyse' ? (fr ? 'Extraction et vérification…' : 'Extracting and checking…') : (fr ? 'Importer un document' : 'Import a document')}
        </Button>
      </div>

      {error && <div className="mt-3"><Alert tone="error">{error}</Alert></div>}
      {saved && (
        <div className="mt-3">
          <Alert tone={saved.rejected.length ? 'warn' : 'info'}>
            {fr ? `${saved.created} élément(s) intégré(s) à la base de connaissances.` : `${saved.created} item(s) added to the knowledge base.`}
            {saved.rejected.map((r, i) => <span key={i} className="block text-xs">✕ {r.title} — {r.reason}</span>)}
          </Alert>
        </div>
      )}

      {result && (
        <div className="mt-4">
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-ink-3">
            <span className="font-medium text-ink">{result.document}</span>
            <span>· {result.proposals.length} {fr ? 'élément(s) trouvé(s)' : 'item(s) found'}</span>
            {result.skipped_out_of_range > 0 && <span>· {result.skipped_out_of_range} {fr ? 'hors période 2006–2046 ignoré(s)' : 'outside 2006–2046 skipped'}</span>}
            <ModeTag mode={result.mode} />
          </div>
          {result.warnings.map((w, i) => <div key={i} className="mb-2"><Alert tone="warn">{w}</Alert></div>)}
          {result.proposals.length === 0 ? (
            <p className="rounded-lg bg-paper px-3 py-4 text-center text-sm text-ink-3">
              {fr ? 'Aucune réalisation datée entre 2006 et 2046 n’a été trouvée dans ce document.' : 'No achievement dated 2006–2046 was found in this document.'}
            </p>
          ) : (
            <ul className="space-y-2">
              {result.proposals.map((p) => (
                <ProposalRow key={p.pid} p={p} choice={choices[p.pid]} onChange={(patch) => set(p.pid, patch)} />
              ))}
            </ul>
          )}
          <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
            <Button variant="ghost" onClick={() => setResult(null)} disabled={busy !== null}>{fr ? 'Tout écarter' : 'Discard all'}</Button>
            <Button variant="primary" onClick={save} disabled={busy !== null || accepted === 0}>
              {busy === 'save' ? <Spinner className="size-4" /> : <Check className="size-4" />}
              {fr ? `Intégrer ${accepted} élément(s)` : `Add ${accepted} item(s)`}
            </Button>
          </div>
        </div>
      )}
    </section>
  )
}

function ProposalRow({ p, choice, onChange }: { p: ImportProposal; choice?: Choice; onChange: (patch: Partial<Choice>) => void }) {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const verdict = VERDICT[p.verdict]
  const accept = choice?.action === 'accept'
  const fixed = finalItem(p, choice ?? { action: 'accept', useCorrection: true })
  const st = KB_STATUS[fixed.status]
  const c = p.correction
  return (
    <li className={cx('rounded-xl border bg-card px-3 py-2.5 transition', accept ? 'border-line-2' : 'border-line opacity-60')}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-ink">{fixed.title}</p>
          <p className="text-[11px] text-muted">
            {shortDate(fixed.date, fixed.date_precision)} · {p.scope} · {CATEGORY_LABELS[p.category]?.[lang] ?? p.category}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Chip className={verdict.style}>{verdict[lang]}</Chip>
          {st && <Chip className={cx('border-2', st.style)}>{st[lang]}</Chip>}
          <div className="ml-1 flex overflow-hidden rounded-full border border-line text-xs" role="group" aria-label={fr ? 'Décision' : 'Decision'}>
            <button type="button" onClick={() => onChange({ action: 'accept' })} aria-pressed={accept}
              className={cx('inline-flex items-center gap-1 px-2.5 py-1', accept ? 'bg-ink text-paper' : 'text-ink-3 hover:text-ink')}>
              <Check className="size-3" />{fr ? 'Intégrer' : 'Add'}
            </button>
            <button type="button" onClick={() => onChange({ action: 'discard' })} aria-pressed={!accept}
              className={cx('inline-flex items-center gap-1 px-2.5 py-1', !accept ? 'bg-ink text-paper' : 'text-ink-3 hover:text-ink')}>
              <X className="size-3" />{fr ? 'Écarter' : 'Discard'}
            </button>
          </div>
        </div>
      </div>
      <p className="mt-1 text-xs text-ink-2">{p.explanation}</p>
      {c && (
        <div className="mt-2 rounded-lg border border-conflict/30 bg-paper px-3 py-2 text-xs">
          <p className="mb-1 font-semibold text-ink-2">{fr ? 'Correction proposée' : 'Suggested correction'}</p>
          {c.date && <p><span className="text-muted">{fr ? 'Date' : 'Date'} : </span><del className="tc">{shortDate(p.date, p.date_precision)}</del> → <ins className="tc">{shortDate(c.date, c.date_precision ?? 'day')}</ins></p>}
          {c.title && c.title !== p.title && <p><span className="text-muted">{fr ? 'Titre' : 'Title'} : </span><del className="tc">{p.title}</del> → <ins className="tc">{c.title}</ins></p>}
          {c.description && <p><span className="text-muted">Description : </span><ins className="tc">{c.description}</ins></p>}
          {c.status && <p><span className="text-muted">{fr ? 'Statut' : 'Status'} : </span><del className="tc">{KB_STATUS[p.status]?.[lang] ?? p.status}</del> → <ins className="tc">{KB_STATUS[c.status]?.[lang] ?? c.status}</ins></p>}
          <label className="mt-1.5 inline-flex items-center gap-1.5 text-ink-2">
            <input type="checkbox" checked={choice?.useCorrection ?? true} onChange={(e) => onChange({ useCorrection: e.target.checked })} />
            {fr ? 'Appliquer la correction' : 'Apply the correction'}
          </label>
        </div>
      )}
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
        {p.quote && <span className="italic">« {p.quote.length > 220 ? p.quote.slice(0, 220) + '…' : p.quote} »</span>}
        {p.evidence.map((e) => <Chip key={e.id} className="border-line bg-paper text-ink-3" title={e.title}>{fr ? 'Base' : 'Base'} · {e.id}</Chip>)}
      </div>
    </li>
  )
}
