import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Check, CheckCheck, Download, FileSearch, ListTree, PenLine, RotateCcw, ShieldAlert,
  ShieldCheck, SpellCheck, Sparkles, Trash2, Undo2, X, XCircle } from 'lucide-react'
import { api, ApiError, type Change, type Changeset, type DocDetail } from '../lib/api'
import { agentMeta } from '../lib/agents'
import { useApp } from '../lib/app-context'
import { useI18n } from '../lib/i18n'
import { Markdown } from '../components/Markdown'
import { Alert, Button, Card, Chip, DiffText, Empty, Eyebrow, ModeTag, Spinner, VerificationTag, cx, formatDate } from '../components/ui'
import type { WorkspaceNavState } from './Workspace'

const KIND_STYLE: Record<string, string> = {
  grammar: 'border-ag-writing/40 text-ag-writing bg-[#f1eafb]',
  style: 'border-ag-writing/40 text-ag-writing bg-[#f1eafb]',
  factual: 'border-conflict/40 text-conflict bg-conflict-soft',
  structure: 'border-info/40 text-info bg-info-soft',
  generated: 'border-ag-report/40 text-ag-report bg-paper-2',
  missing_info: 'border-pending/40 text-pending bg-pending-soft',
}

export default function DocumentEditor() {
  const { docId } = useParams()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const { t, lang } = useI18n()
  const { refreshDocuments } = useApp()
  const [doc, setDoc] = useState<DocDetail | null>(null)
  const [cs, setCs] = useState<Changeset | null>(null)
  const [focus, setFocus] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [manual, setManual] = useState<string | null>(null)
  const [viewVersion, setViewVersion] = useState<{ id: string; version_no: number; content: string } | null>(null)
  const [leftTab, setLeftTab] = useState<'outline' | 'versions'>('outline')

  const csId = params.get('cs')

  const loadDoc = useCallback(async () => {
    if (!docId) return
    try {
      const d = await api.document(docId)
      setDoc(d)
      return d
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    }
  }, [docId])

  useEffect(() => { loadDoc() }, [loadDoc])
  // Pick the change set from the URL, otherwise the most recent open one.
  useEffect(() => {
    if (!doc) return
    const target = csId ?? doc.changesets.find((c) => c.status === 'open')?.id
    if (!target) { setCs(null); return }
    api.changeset(target).then(setCs).catch(() => setCs(null))
  }, [doc?.id, doc?.changesets.length, csId]) // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setError(null)
    try { await fn() } catch (e) { setError(e instanceof ApiError ? e.message : String(e)) } finally { setBusy(false) }
  }

  const decide = (c: Change, status: string, finalText?: string) => run(async () => { setCs(await api.updateChange(cs!.id, c.id, status, finalText)) })
  const bulk = (status: string) => run(async () => { setCs(await api.bulk(cs!.id, status)) })
  const apply = () => run(async () => {
    const res = await api.apply(cs!.id)
    setCs(res.changeset)
    setDoc({ ...res.document, changesets: doc!.changesets.map((c) => c.id === res.changeset.id ? { ...c, status: 'applied' } : c) })
    setNotice(lang === 'fr' ? `Version ${res.version.version_no} créée. L’original reste disponible dans l’historique.`
      : `Version ${res.version.version_no} created. The original remains available in the history.`)
    refreshDocuments()
    loadDoc()
  })
  const discard = () => run(async () => { setCs(await api.discard(cs!.id)); loadDoc() })

  const askAgents = (prompt: string) => {
    const state: WorkspaceNavState = { prefill: prompt, documentIds: [doc!.id], autoSend: true }
    navigate('/workspace', { state })
  }

  if (!doc) return <div className="flex h-full items-center justify-center">{error ? <Alert tone="error">{error}</Alert> : <Spinner className="size-6" />}</div>

  const sectionIds = new Map(doc.structure.filter((s) => s.level > 0).map((s) => [s.start, `sec-${s.id}`]))
  const pending = cs?.changes.filter((c) => c.status === 'pending').length ?? 0
  const csOpen = cs?.status === 'open'
  const isGenerated = doc.origin === 'generated'
  const actions = [
    { icon: SpellCheck, label: t('ed.act.correct'), prompt: lang === 'fr' ? 'Corrige les fautes d’orthographe et de grammaire de ce document.' : 'Correct the spelling and grammar mistakes in this document.' },
    { icon: ShieldCheck, label: t('ed.act.verify'), prompt: lang === 'fr' ? 'Trouve les contradictions et incohérences de dates ou de chiffres.' : 'Find contradictions and inconsistent dates or figures.' },
    { icon: ListTree, label: t('ed.act.missing'), prompt: lang === 'fr' ? 'Quelles informations ou sections manquent dans ce document ?' : 'Which information or sections are missing in this document?' },
    { icon: FileSearch, label: t('ed.act.summarize'), prompt: lang === 'fr' ? 'Résume ce document et identifie les informations les plus importantes.' : 'Summarize this document and identify the most important information.' },
  ]

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* header */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3">
        <div className="flex min-w-0 items-center gap-3">
          <Button variant="ghost" size="sm" onClick={() => navigate(-1)} aria-label={t('common.back')}><ArrowLeft className="size-4" /></Button>
          <div className="min-w-0">
            <h1 className="truncate font-display text-xl font-semibold">{doc.title}</h1>
            <p className="text-xs text-muted">{doc.filename} · {doc.kind.toUpperCase()} · v{doc.current_version?.version_no} · {doc.stats.words ?? 0} {t('common.words')}
              {doc.expires_at && <> · {lang === 'fr' ? 'suppression auto.' : 'auto-deletion'} {formatDate(doc.expires_at, lang, true)}</>}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {actions.map((a) => (
            <Button key={a.label} size="sm" variant="subtle" onClick={() => askAgents(a.prompt)} title={t('ed.actions')}><a.icon className="size-3.5" />{a.label}</Button>
          ))}
          <ExportMenu docId={doc.id} versionId={viewVersion?.id} />
          <Button size="sm" variant="ghost" title={t('common.delete')} onClick={() => run(async () => {
            if (!confirm(lang === 'fr' ? 'Supprimer ce document et toutes ses versions ?' : 'Delete this document and all its versions?')) return
            await api.deleteDocument(doc.id); refreshDocuments(); navigate('/workspace')
          })}><Trash2 className="size-4" /></Button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        {/* left: outline & versions */}
        <aside className="hidden w-60 shrink-0 flex-col border-r border-line bg-paper-2/50 md:flex">
          <div className="flex border-b border-line px-2">
            {(['outline', 'versions'] as const).map((k) => (
              <button key={k} onClick={() => setLeftTab(k)} className={cx('flex-1 border-b-2 py-2 text-xs font-medium',
                leftTab === k ? 'border-accent text-ink' : 'border-transparent text-muted')}>{k === 'outline' ? t('ed.outline') : `${t('ed.versions')} (${doc.versions.length})`}</button>
            ))}
          </div>
          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto p-3">
            {leftTab === 'outline' ? (
              <ol className="space-y-0.5 text-sm">
                {doc.structure.filter((s) => s.level > 0).map((s) => (
                  <li key={s.id} style={{ paddingLeft: (s.level - 1) * 10 }}>
                    <a href={`#sec-${s.id}`} onClick={(e) => { e.preventDefault(); document.getElementById(`sec-${s.id}`)?.scrollIntoView({ behavior: 'smooth' }) }}
                      className="block truncate rounded px-1.5 py-1 text-ink-3 hover:bg-card hover:text-ink">{s.title}</a>
                  </li>
                ))}
                {doc.structure.filter((s) => s.level > 0).length === 0 && <li className="text-xs text-muted">—</li>}
              </ol>
            ) : (
              <ol className="space-y-2">
                {[...doc.versions].reverse().map((v) => {
                  const current = v.id === doc.current_version?.id
                  return (
                    <li key={v.id} className={cx('rounded-lg border p-2 text-xs', viewVersion?.id === v.id ? 'border-accent bg-card' : 'border-line bg-card/60')}>
                      <p className="flex items-center justify-between font-semibold text-ink-2">v{v.version_no}
                        {current && <Chip className="border-verify/40 bg-verify-soft text-verify">{t('ed.current')}</Chip>}</p>
                      <p className="text-muted">{v.note || v.source}</p>
                      <p className="font-mono text-[10px] text-muted">{formatDate(v.created_at, lang, true)}</p>
                      <div className="mt-1.5 flex gap-1">
                        {!current && <Button size="sm" variant="ghost" onClick={() => run(async () => setViewVersion(await api.version(doc.id, v.id)))}>{t('ed.view')}</Button>}
                        {!current && <Button size="sm" variant="outline" onClick={() => run(async () => {
                          setDoc(await api.restore(doc.id, v.id)); setViewVersion(null); setNotice(lang === 'fr' ? `Version ${v.version_no} restaurée (nouvelle version créée).` : `Version ${v.version_no} restored (new version created).`)
                        })}><RotateCcw className="size-3" />{t('ed.restore')}</Button>}
                      </div>
                    </li>
                  )
                })}
              </ol>
            )}
          </div>
        </aside>

        {/* center: document */}
        <section className="scroll-thin min-w-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-4 px-6 py-6">
            {error && <Alert tone="error">{error}</Alert>}
            {notice && <Alert tone="info"><span className="flex-1">{notice}</span><button onClick={() => setNotice(null)} aria-label={t('common.close')}><X className="size-4" /></button></Alert>}
            {doc.injection_flags.length > 0 && (
              <Alert tone="error"><span><ShieldAlert className="mr-1 inline size-4" />{t('ed.injection')}
                <span className="mt-1 block font-mono text-xs">{doc.injection_flags.slice(0, 3).map((f) => `« ${f.excerpt} »`).join(' · ')}</span></span></Alert>
            )}
            {viewVersion && (
              <Alert tone="info"><span className="flex-1">{t('ed.viewing_version')} {viewVersion.version_no}.</span>
                <button className="underline" onClick={() => setViewVersion(null)}>{t('ed.back_current')}</button></Alert>
            )}
            {cs && csOpen && !cs.is_current_base && <Alert>{t('ed.stale')}</Alert>}

            <Card className="px-8 py-8">
              {viewVersion ? <Markdown text={viewVersion.content} markAi={isGenerated} />
                : manual !== null ? (
                  <div className="space-y-2">
                    <Eyebrow>{t('ed.manual')}</Eyebrow>
                    <textarea value={manual} onChange={(e) => setManual(e.target.value)} rows={28} aria-label={t('ed.manual')}
                      className="w-full resize-y rounded-lg border border-line bg-paper p-3 font-mono text-sm leading-relaxed focus:outline-none" />
                    <div className="flex justify-end gap-2">
                      <Button variant="ghost" onClick={() => setManual(null)}>{t('common.cancel')}</Button>
                      <Button variant="primary" disabled={busy || manual === doc.content} onClick={() => run(async () => {
                        setDoc(await api.saveVersion(doc.id, manual, lang === 'fr' ? 'Édition manuelle' : 'Manual edit')); setManual(null); refreshDocuments()
                      })}>{t('ed.save_version')}</Button>
                    </div>
                  </div>
                ) : cs && csOpen ? (
                  <TrackedText cs={cs} focus={focus} onFocus={setFocus} />
                ) : (
                  <Markdown text={doc.content} markAi={isGenerated} sectionIds={sectionIds} />
                )}
            </Card>
            {!viewVersion && manual === null && !(cs && csOpen) && (
              <div className="flex justify-end"><Button variant="outline" size="sm" onClick={() => setManual(doc.content)}><PenLine className="size-3.5" />{t('ed.manual')}</Button></div>
            )}
            {isGenerated && <p className="flex items-center gap-1.5 text-xs text-muted"><Sparkles className="size-3 text-ag-writing" />{t('ed.ai_paragraph')}</p>}
          </div>
        </section>

        {/* right: review */}
        <aside className="flex w-[360px] shrink-0 flex-col border-l border-line bg-paper-2/40">
          <div className="border-b border-line px-4 py-3">
            <Eyebrow>{t('ed.review')}</Eyebrow>
            {doc.changesets.length > 1 && (
              <select value={cs?.id ?? ''} onChange={(e) => { params.set('cs', e.target.value); setParams(params, { replace: true }) }}
                className="mt-1.5 w-full rounded-md border border-line bg-card px-2 py-1 text-xs" aria-label={t('ed.review')}>
                {doc.changesets.map((c) => <option key={c.id} value={c.id}>{c.title} · {c.status} · {formatDate(c.created_at, lang, true)}</option>)}
              </select>
            )}
          </div>
          {!cs ? <div className="p-4"><Empty title={t('ed.no_changes')} /></div> : (
            <>
              <div className="space-y-2 border-b border-line px-4 py-3">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-sm font-semibold" style={{ color: agentMeta(cs.agent).color }}>{cs.title}</span>
                  <ModeTag mode={cs.mode} />
                  {cs.status !== 'open' && <Chip className="border-line bg-paper text-muted">{cs.status}</Chip>}
                </div>
                <div className="flex gap-3 font-mono text-[11px] text-muted">
                  <span>{cs.counts.pending ?? 0} pending</span><span className="text-verify">{(cs.counts.accepted ?? 0) + (cs.counts.edited ?? 0)} ✓</span><span className="text-conflict">{cs.counts.rejected ?? 0} ✕</span>
                </div>
                {csOpen && (
                  <>
                    <div className="flex flex-wrap gap-1.5">
                      <Button size="sm" variant="accept" disabled={busy} onClick={() => bulk('accepted')}><CheckCheck className="size-3.5" />{t('ed.accept_all')}</Button>
                      <Button size="sm" variant="reject" disabled={busy} onClick={() => bulk('rejected')}><XCircle className="size-3.5" />{t('ed.reject_all')}</Button>
                      <Button size="sm" variant="ghost" disabled={busy} onClick={discard}>{t('ed.discard')}</Button>
                    </div>
                    <Button variant="primary" className="w-full" disabled={busy || pending > 0 || !cs.is_current_base} onClick={apply}>
                      {busy ? <Spinner /> : <Check className="size-4" />}{t('ed.apply')}
                    </Button>
                    <p className="text-[11px] text-muted">{t('ed.apply_hint')}</p>
                  </>
                )}
              </div>
              <ol className="scroll-thin min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
                {cs.changes.map((c) => (
                  <ChangeCard key={c.id} c={c} open={csOpen} busy={busy} focused={focus === c.id} onFocus={() => {
                    setFocus(c.id); document.getElementById(`chg-${c.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
                  }} onDecide={decide} />
                ))}
              </ol>
            </>
          )}
        </aside>
      </div>
    </div>
  )
}

/** Base text of the change set with every proposal shown in place (deletion + insertion). */
function TrackedText({ cs, focus, onFocus }: { cs: Changeset; focus: string | null; onFocus: (id: string) => void }) {
  const parts = useMemo(() => {
    const out: ({ text: string } | { change: Change })[] = []
    let pos = 0
    for (const c of [...cs.changes].sort((a, b) => a.start - b.start)) {
      if (c.start < pos) continue
      out.push({ text: cs.base_content.slice(pos, c.start) })
      out.push({ change: c })
      pos = c.end
    }
    out.push({ text: cs.base_content.slice(pos) })
    return out
  }, [cs])
  // Whole-section insertions (generated reports, placeholders): render each proposal as a formatted block.
  const blockMode = cs.changes.length > 0 && cs.changes.every((c) => !c.original_text.trim())
  if (blockMode) {
    return (
      <div className="space-y-3">
        {parts.map((p, i) => {
          if ('text' in p) return p.text.trim() ? <Markdown key={i} text={p.text} /> : null
          const c = p.change
          const final = c.status === 'edited' ? c.final_text ?? '' : c.suggested_text
          return (
            <div key={i} id={`chg-${c.id}`} role="button" tabIndex={0} onClick={() => onFocus(c.id)} onKeyDown={(e) => e.key === 'Enter' && onFocus(c.id)}
              className={cx('cursor-pointer rounded-lg border-l-4 py-1 pl-4 pr-2 transition',
                c.status === 'rejected' ? 'border-conflict/50 opacity-40' : c.status === 'pending' ? 'border-pending bg-pending-soft/30' : 'border-verify bg-verify-soft/30',
                focus === c.id && 'ring-2 ring-accent/50')}>
              {c.status === 'rejected' ? <p className="text-xs italic text-muted">{c.explanation}</p> : <Markdown text={final} markAi />}
            </div>
          )
        })}
      </div>
    )
  }
  return (
    <div className="whitespace-pre-wrap font-[450] leading-[1.75] text-[15px] text-ink-2">
      {parts.map((p, i) => {
        if ('text' in p) return <Fragment key={i}>{p.text}</Fragment>
        const c = p.change
        const final = c.status === 'edited' ? c.final_text ?? '' : c.suggested_text
        const cls = c.status === 'rejected' ? 'opacity-60' : ''
        return (
          <span key={i} id={`chg-${c.id}`} role="button" tabIndex={0} onClick={() => onFocus(c.id)} onKeyDown={(e) => e.key === 'Enter' && onFocus(c.id)}
            className={cx('cursor-pointer rounded-sm transition-shadow', cls, focus === c.id && 'ring-2 ring-accent/60 ring-offset-1')}>
            {c.status === 'rejected' ? <span className="underline decoration-dotted decoration-muted">{c.original_text}</span> : (
              <>
                {c.original_text && <del className="tc">{c.original_text}</del>}
                {final && <ins className={cx('tc', c.status === 'pending' && 'opacity-90')}>{final}</ins>}
              </>
            )}
          </span>
        )
      })}
    </div>
  )
}

function ChangeCard({ c, open, busy, focused, onFocus, onDecide }: {
  c: Change; open: boolean; busy: boolean; focused: boolean; onFocus: () => void
  onDecide: (c: Change, status: string, finalText?: string) => void
}) {
  const { t, lang } = useI18n()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(c.final_text ?? c.suggested_text)
  const statusCls = c.status === 'accepted' || c.status === 'edited' ? 'border-l-verify' : c.status === 'rejected' ? 'border-l-conflict' : 'border-l-pending'
  return (
    <li className={cx('rounded-lg border border-l-4 border-line bg-card p-3 text-sm', statusCls, focused && 'ring-2 ring-accent/40')} onClick={onFocus}>
      <div className="mb-1.5 flex flex-wrap items-center gap-1">
        <Chip className={KIND_STYLE[c.kind] ?? KIND_STYLE.structure}>{c.kind}</Chip>
        <VerificationTag status={c.verification_status} />
        <span className="ml-auto font-mono text-[10px] uppercase text-muted">{c.status}</span>
      </div>
      {c.original_text.trim() ? (
        <p className="mb-1.5 text-[13px] leading-snug">
          <span className="text-muted">{c.context_before?.slice(-50)}</span>
          <DiffText ops={c.diff} />
          <span className="text-muted">{c.context_after?.slice(0, 50)}</span>
        </p>
      ) : (
        <div className="relative mb-1.5 max-h-36 overflow-hidden rounded bg-verify-soft/40 px-2 py-1 text-[12px] [&_*]:!text-[12px] [&_[role=heading]]:!mt-0">
          <Markdown text={c.status === 'edited' ? c.final_text ?? '' : c.suggested_text} className="!space-y-1" />
          <span className="absolute inset-x-0 bottom-0 h-6 bg-gradient-to-t from-card to-transparent" aria-hidden />
        </div>
      )}
      {c.explanation && <p className="text-xs text-ink-3">{c.explanation}</p>}
      {c.sources.length > 0 && (
        <ul className="mt-1.5 space-y-0.5">
          {c.sources.map((s) => (
            <li key={s.id} className="text-[11px] text-muted">
              <span className="font-mono">{s.id}</span> — {s.title}
              {s.source_url && <> · <a href={s.source_url} target="_blank" rel="noreferrer noopener" className="text-info underline">{s.source_name ?? 'source'}</a></>}
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <div className="mt-2 space-y-1.5" onClick={(e) => e.stopPropagation()}>
          <textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={Math.min(10, Math.max(2, draft.split('\n').length + 1))}
            className="w-full rounded-md border border-line bg-paper p-2 font-mono text-xs" aria-label={t('ed.edit')} />
          <div className="flex justify-end gap-1">
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{t('common.cancel')}</Button>
            <Button size="sm" variant="primary" disabled={busy} onClick={() => { onDecide(c, 'edited', draft); setEditing(false) }}>{t('common.save')}</Button>
          </div>
        </div>
      )}
      {open && !editing && (
        <div className="mt-2 flex flex-wrap gap-1" onClick={(e) => e.stopPropagation()}>
          {c.status === 'pending' ? (
            <>
              <Button size="sm" variant="accept" disabled={busy} onClick={() => onDecide(c, 'accepted')}><Check className="size-3" />{t('ed.accept')}</Button>
              <Button size="sm" variant="reject" disabled={busy} onClick={() => onDecide(c, 'rejected')}><X className="size-3" />{t('ed.reject')}</Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => setEditing(true)}><PenLine className="size-3" />{t('ed.edit')}</Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDecide(c, 'pending')}><Undo2 className="size-3" />{t('ed.undo')}</Button>
          )}
        </div>
      )}
      {c.kind === 'missing_info' && c.status === 'pending' && (
        <p className="mt-1.5 text-[11px] text-pending">{lang === 'fr' ? 'Contenu à compléter par vous : rien n’est inventé.' : 'Content for you to complete: nothing is invented.'}</p>
      )}
    </li>
  )
}

function ExportMenu({ docId, versionId }: { docId: string; versionId?: string }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  return (
    <div className="relative">
      <Button size="sm" variant="primary" onClick={() => setOpen(!open)} aria-expanded={open}><Download className="size-3.5" />{t('common.export')}</Button>
      {open && (
        <div className="absolute right-0 z-30 mt-1 w-40 overflow-hidden rounded-lg border border-line bg-card shadow-lg" onMouseLeave={() => setOpen(false)}>
          {[['docx', 'Word (.docx)'], ['pdf', 'PDF'], ['md', 'Markdown'], ['txt', 'Texte (.txt)']].map(([f, label]) => (
            <a key={f} href={api.exportUrl(docId, f, versionId)} download onClick={() => setOpen(false)}
              className="flex items-center gap-2 px-3 py-2 text-sm hover:bg-paper">{label}</a>
          ))}
        </div>
      )}
    </div>
  )
}


