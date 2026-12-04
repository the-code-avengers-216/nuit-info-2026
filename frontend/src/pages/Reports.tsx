import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowDown, ArrowUp, FileText, Plus, ScrollText, X } from 'lucide-react'
import { api, ApiError, waitForDocument, type ReportSpec, type Review } from '../lib/api'
import { useApp } from '../lib/app-context'
import { useI18n } from '../lib/i18n'
import { ReviewBadge } from '../components/Blocks'
import { Alert, Button, Card, Empty, Eyebrow, Spinner, cx, formatDate } from '../components/ui'

export interface ReportsNavState { spec?: Partial<ReportSpec>; documentIds?: string[] }

const DEFAULT_SECTIONS = {
  fr: ['Synthèse', 'Introduction', 'Contexte et chronologie', 'Analyse', 'Conclusion et recommandations'],
  en: ['Executive summary', 'Introduction', 'Context and timeline', 'Analysis', 'Conclusion and recommendations'],
}

interface ReportRow {
  id: string; title: string; document_id: string; run_id: string; spec: ReportSpec; review: Review | null
  sources: number; created_at: string; versions: number
}

export default function Reports() {
  const { t, lang } = useI18n()
  const { documents, refreshDocuments } = useApp()
  const location = useLocation()
  const navigate = useNavigate()
  const [spec, setSpec] = useState<ReportSpec>(() => ({
    title: '', subject: '', audience: '', language: lang, length: 'medium',
    style: lang === 'fr' ? 'professionnel' : 'professional', sections: DEFAULT_SECTIONS[lang], instructions: '',
  }))
  const [docIds, setDocIds] = useState<string[]>([])
  const [newSection, setNewSection] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [reports, setReports] = useState<ReportRow[]>([])

  useEffect(() => { api.reports().then(setReports).catch(() => {}) }, [])
  useEffect(() => {
    const state = location.state as ReportsNavState | null
    if (!state) return
    if (state.spec) setSpec((s) => ({ ...s, ...state.spec, sections: state.spec?.sections ?? DEFAULT_SECTIONS[state.spec?.language ?? s.language] }))
    if (state.documentIds) {
      setDocIds(state.documentIds)
      Promise.all(state.documentIds.map((id) => waitForDocument(id))).then(() => refreshDocuments())
    }
    navigate(location.pathname, { replace: true, state: null })
  }, [location.state]) // eslint-disable-line react-hooks/exhaustive-deps

  const set = <K extends keyof ReportSpec>(k: K, v: ReportSpec[K]) => setSpec((s) => ({ ...s, [k]: v }))
  const moveSection = (i: number, d: -1 | 1) => setSpec((s) => {
    const sections = [...s.sections]
    const j = i + d
    if (j < 0 || j >= sections.length) return s
    ;[sections[i], sections[j]] = [sections[j], sections[i]]
    return { ...s, sections }
  })
  const pendingDocs = docIds.some((id) => documents.find((d) => d.id === id)?.status === 'processing')

  const submit = async () => {
    setBusy(true); setError(null)
    try {
      const res = await api.generateReport(spec, docIds)
      navigate(`/workspace/${res.conversation_id}?run=${res.run_id}`)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally { setBusy(false) }
  }

  const input = 'h-9 w-full rounded-lg border border-line bg-paper px-3 text-sm focus:border-ink-3 focus:outline-none'
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-8 lg:grid-cols-[1fr_340px]">
        <div>
          <Eyebrow>{t('nav.reports')}</Eyebrow>
          <h1 className="font-display text-3xl font-semibold">{t('rep.title')}</h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-3">{t('rep.sub')}</p>

          <Card className="mt-6 space-y-4 p-5">
            <div className="grid gap-4 md:grid-cols-2">
              <label className="space-y-1 md:col-span-2"><span className="text-xs font-medium text-ink-3">{t('rep.f.title')} *</span>
                <input className={input} value={spec.title} onChange={(e) => set('title', e.target.value)} required /></label>
              <label className="space-y-1 md:col-span-2"><span className="text-xs font-medium text-ink-3">{t('rep.f.subject')} *</span>
                <textarea className={cx(input, 'h-auto py-2')} rows={2} value={spec.subject} onChange={(e) => set('subject', e.target.value)} /></label>
              <label className="space-y-1"><span className="text-xs font-medium text-ink-3">{t('rep.f.audience')}</span>
                <input className={input} value={spec.audience} onChange={(e) => set('audience', e.target.value)} /></label>
              <label className="space-y-1"><span className="text-xs font-medium text-ink-3">{t('rep.f.style')}</span>
                <input className={input} value={spec.style} onChange={(e) => set('style', e.target.value)} /></label>
              <label className="space-y-1"><span className="text-xs font-medium text-ink-3">{t('rep.f.language')}</span>
                <select className={input} value={spec.language} onChange={(e) => set('language', e.target.value as 'fr' | 'en')}>
                  <option value="fr">Français</option><option value="en">English</option></select></label>
              <div className="space-y-1"><span className="text-xs font-medium text-ink-3">{t('rep.f.length')}</span>
                <div className="flex gap-1" role="radiogroup" aria-label={t('rep.f.length')}>
                  {(['short', 'medium', 'long'] as const).map((l) => (
                    <button key={l} role="radio" aria-checked={spec.length === l} onClick={() => set('length', l)}
                      className={cx('h-9 flex-1 rounded-lg border text-sm', spec.length === l ? 'border-ink bg-ink text-paper' : 'border-line bg-paper text-ink-3')}>
                      {t(`rep.${l}`)}</button>
                  ))}
                </div>
              </div>
            </div>

            <div className="space-y-1.5">
              <span className="text-xs font-medium text-ink-3">{t('rep.f.sections')}</span>
              <ol className="space-y-1">
                {spec.sections.map((s, i) => (
                  <li key={`${s}-${i}`} className="flex items-center gap-2 rounded-lg border border-line bg-paper px-2 py-1">
                    <span className="w-5 font-mono text-xs text-muted">{i + 1}</span>
                    <input value={s} onChange={(e) => set('sections', spec.sections.map((x, j) => (j === i ? e.target.value : x)))}
                      className="h-7 flex-1 bg-transparent text-sm focus:outline-none" aria-label={`Section ${i + 1}`} />
                    <button onClick={() => moveSection(i, -1)} aria-label="up" className="text-muted hover:text-ink"><ArrowUp className="size-3.5" /></button>
                    <button onClick={() => moveSection(i, 1)} aria-label="down" className="text-muted hover:text-ink"><ArrowDown className="size-3.5" /></button>
                    <button onClick={() => set('sections', spec.sections.filter((_, j) => j !== i))} aria-label="remove" className="text-muted hover:text-conflict"><X className="size-3.5" /></button>
                  </li>
                ))}
              </ol>
              <div className="flex gap-2">
                <input className={input} value={newSection} onChange={(e) => setNewSection(e.target.value)} placeholder={t('rep.f.add_section')}
                  onKeyDown={(e) => { if (e.key === 'Enter' && newSection.trim()) { set('sections', [...spec.sections, newSection.trim()]); setNewSection('') } }} />
                <Button variant="outline" disabled={!newSection.trim() || spec.sections.length >= 15}
                  onClick={() => { set('sections', [...spec.sections, newSection.trim()]); setNewSection('') }}><Plus className="size-4" /></Button>
              </div>
            </div>

            <label className="block space-y-1"><span className="text-xs font-medium text-ink-3">{t('rep.f.instructions')}</span>
              <textarea className={cx(input, 'h-auto py-2')} rows={3} value={spec.instructions} onChange={(e) => set('instructions', e.target.value)} /></label>

            <div className="space-y-1.5">
              <span className="text-xs font-medium text-ink-3">{t('rep.f.documents')} ({docIds.length}/5)</span>
              {documents.filter((d) => d.status !== 'failed').length === 0 ? <p className="text-xs text-muted">{t('dash.empty_docs')}</p> : (
                <div className="flex flex-wrap gap-1.5">
                  {documents.filter((d) => d.status !== 'failed').map((d) => {
                    const on = docIds.includes(d.id)
                    return (
                      <button key={d.id} onClick={() => setDocIds(on ? docIds.filter((x) => x !== d.id) : [...docIds, d.id].slice(-5))} aria-pressed={on}
                        className={cx('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs', on ? 'border-ag-analysis bg-info-soft text-ag-analysis' : 'border-line bg-paper text-ink-3')}>
                        {d.status === 'processing' ? <Spinner className="size-3" /> : <FileText className="size-3" />}{d.title || d.filename}
                      </button>
                    )
                  })}
                </div>
              )}
            </div>

            {error && <Alert tone="error">{error}</Alert>}
            <div className="flex justify-end">
              <Button variant="primary" disabled={busy || pendingDocs || spec.title.trim().length < 2 || spec.subject.trim().length < 2} onClick={submit}>
                {busy || pendingDocs ? <Spinner /> : <ScrollText className="size-4" />}{t('rep.generate')}
              </Button>
            </div>
          </Card>
        </div>

        <aside>
          <Eyebrow className="mb-2">{t('rep.list')}</Eyebrow>
          {reports.length === 0 ? <Empty title={t('common.none')} /> : (
            <ul className="space-y-2">
              {reports.map((r) => (
                <li key={r.id}>
                  <Link to={`/documents/${r.document_id}`} className="block rounded-xl border border-line bg-card p-3 hover:border-line-2">
                    <p className="font-display text-base font-semibold leading-tight">{r.title}</p>
                    <p className="mt-0.5 text-[11px] text-muted">{formatDate(r.created_at, lang, true)} · {r.sources} sources · {r.versions} versions</p>
                    {r.review && <div className="mt-1.5"><ReviewBadge review={r.review} /></div>}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>
    </div>
  )
}
