import { useEffect, useMemo, useState } from 'react'
import { ExternalLink, Search } from 'lucide-react'
import { api, ApiError, type KBEvent } from '../lib/api'
import { CATEGORY_LABELS, KB_STATUS } from '../lib/agents'
import { useApp } from '../lib/app-context'
import { useI18n } from '../lib/i18n'
import { KbImport } from '../components/KbImport'
import { Alert, Button, Chip, Empty, Eyebrow, Spinner, cx } from '../components/ui'

const CUTOFF_YEAR = 2026

export default function Knowledge() {
  const { t, lang } = useI18n()
  const { health } = useApp()
  const [q, setQ] = useState('')
  const [semantic, setSemantic] = useState(false)
  const [categories, setCategories] = useState<string[]>([])
  const [statuses, setStatuses] = useState<string[]>([])
  const [yearFrom, setYearFrom] = useState(2006)
  const [yearTo, setYearTo] = useState(2046)
  const [scope, setScope] = useState('')
  const [items, setItems] = useState<KBEvent[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [stats, setStats] = useState<{ by_status: Record<string, number>; total: number } | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => { api.kbStats().then(setStats).catch(() => {}) }, [reload])

  useEffect(() => {
    const handle = window.setTimeout(async () => {
      const p = new URLSearchParams()
      if (q.trim()) p.set('q', q.trim())
      if (semantic && q.trim()) p.set('semantic', 'true')
      categories.forEach((c) => p.append('category', c))
      statuses.forEach((s) => p.append('status', s))
      p.set('year_from', String(yearFrom)); p.set('year_to', String(yearTo))
      if (scope.trim()) p.set('scope', scope.trim())
      p.set('limit', '200')
      setLoading(true); setError(null)
      try {
        const res = await api.kbEvents(p)
        setItems(res.items); setTotal(res.total)
      } catch (e) {
        setError(e instanceof ApiError ? e.message : String(e))
      } finally { setLoading(false) }
    }, 250)
    return () => window.clearTimeout(handle)
  }, [q, semantic, categories, statuses, yearFrom, yearTo, scope, reload])

  const byYear = useMemo(() => {
    const m = new Map<number, KBEvent[]>()
    for (const e of items) m.set(e.year, [...(m.get(e.year) ?? []), e])
    return [...m.entries()].sort((a, b) => a[0] - b[0])
  }, [items])

  const toggle = (list: string[], set: (v: string[]) => void, v: string) => set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v])
  const semanticAvailable = health?.retrieval.mode === 'hybrid'

  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 py-8">
        <Eyebrow>{stats ? `${stats.total} records` : ''}</Eyebrow>
        <h1 className="font-display text-3xl font-semibold">{t('kb.title')}</h1>
        <p className="mt-1 max-w-2xl text-sm text-ink-3">{t('kb.sub')}</p>

        <KbImport onSaved={() => setReload((n) => n + 1)} />

        {/* legend */}
        <div className="mt-4 flex flex-wrap gap-2">
          {Object.entries(KB_STATUS).map(([k, s]) => (
            <button key={k} onClick={() => toggle(statuses, setStatuses, k)} aria-pressed={statuses.includes(k)}
              className={cx('inline-flex items-center gap-1.5 rounded-full border-2 px-2.5 py-1 text-xs font-medium transition', s.style,
                statuses.length > 0 && !statuses.includes(k) && 'opacity-40')}>
              {s[lang]}{stats?.by_status[k] !== undefined && <span className="font-mono opacity-70">{stats.by_status[k]}</span>}
            </button>
          ))}
        </div>

        {/* filters */}
        <div className="mt-5 grid gap-3 rounded-xl border border-line bg-card p-4 md:grid-cols-[1fr_auto_auto]">
          <label className="flex items-center gap-2 rounded-lg border border-line bg-paper px-3">
            <Search className="size-4 text-muted" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('kb.search')} aria-label={t('kb.search')}
              className="h-9 flex-1 bg-transparent text-sm focus:outline-none" />
            {loading && <Spinner className="size-3.5 text-muted" />}
          </label>
          <div className="flex items-center gap-2 text-sm">
            <span className="text-muted">{t('kb.from')}</span>
            <input type="number" min={2006} max={2046} value={yearFrom} onChange={(e) => setYearFrom(Number(e.target.value))} aria-label={t('kb.from')}
              className="h-9 w-20 rounded-lg border border-line bg-paper px-2 font-mono" />
            <span className="text-muted">{t('kb.to')}</span>
            <input type="number" min={2006} max={2046} value={yearTo} onChange={(e) => setYearTo(Number(e.target.value))} aria-label={t('kb.to')}
              className="h-9 w-20 rounded-lg border border-line bg-paper px-2 font-mono" />
          </div>
          <input value={scope} onChange={(e) => setScope(e.target.value)} placeholder={t('kb.scope')} aria-label={t('kb.scope')}
            className="h-9 rounded-lg border border-line bg-paper px-3 text-sm" />
          <div className="flex flex-wrap items-center gap-1.5 md:col-span-3">
            {Object.entries(CATEGORY_LABELS).map(([k, l]) => (
              <button key={k} onClick={() => toggle(categories, setCategories, k)} aria-pressed={categories.includes(k)}
                className={cx('rounded-full border px-2.5 py-0.5 text-xs', categories.includes(k) ? 'border-ink bg-ink text-paper' : 'border-line bg-paper text-ink-3 hover:border-line-2')}>
                {l[lang]}
              </button>
            ))}
            <label className={cx('ml-auto inline-flex items-center gap-1.5 text-xs', !semanticAvailable && 'opacity-50')}
              title={semanticAvailable ? '' : 'Embeddings unavailable on the server: keyword search only'}>
              <input type="checkbox" checked={semantic} disabled={!semanticAvailable} onChange={(e) => setSemantic(e.target.checked)} />{t('kb.semantic')}
            </label>
            <Button size="sm" variant="ghost" onClick={() => { setQ(''); setCategories([]); setStatuses([]); setYearFrom(2006); setYearTo(2046); setScope(''); setSemantic(false) }}>{t('kb.reset')}</Button>
          </div>
        </div>

        {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}
        <p className="mt-4 text-xs text-muted">{total} {t('kb.results')}{total > items.length && ` · ${items.length} affichés`}</p>

        {/* timeline */}
        {items.length === 0 && !loading ? <Empty title={t('common.none')} /> : (
          <div className="relative mt-4">
            <span className="absolute bottom-0 left-[54px] top-0 w-px bg-line" aria-hidden />
            {byYear.map(([year, events]) => (
              <section key={year} className="relative mb-6">
                {year > CUTOFF_YEAR && byYear.find(([y]) => y > CUTOFF_YEAR)?.[0] === year && (
                  <div className="mb-4 ml-[70px] rounded-lg border border-dashed border-pending/60 bg-pending-soft px-3 py-2 text-xs text-pending-ink">
                    {lang === 'fr' ? 'Au-delà de cette ligne : aucun fait établi. Programmations, annonces, prévisions, scénarios et hypothèses uniquement.'
                      : 'Beyond this line: no established facts. Scheduled events, announcements, forecasts, scenarios and hypotheses only.'}
                  </div>
                )}
                <div className="flex gap-4">
                  <div className="w-[40px] shrink-0 pt-1 text-right font-display text-lg font-semibold text-ink">{year}</div>
                  <span className={cx('z-10 mt-2.5 size-3 shrink-0 rounded-full border-2', year > CUTOFF_YEAR ? 'border-pending bg-paper' : 'border-ink bg-ink')} aria-hidden />
                  <ul className="min-w-0 flex-1 space-y-2">
                    {events.map((e) => {
                      const st = KB_STATUS[e.status]
                      const expanded = open === e.id
                      return (
                        <li key={e.id} className={cx('rounded-xl border-2 bg-card px-3 py-2', e.is_fact ? 'border-line' : 'border-dashed border-line-2', !e.is_fact && e.status !== 'scheduled' && 'hatched')}>
                          <button className="flex w-full items-start justify-between gap-3 text-left" onClick={() => setOpen(expanded ? null : e.id)} aria-expanded={expanded}>
                            <span className="min-w-0">
                              <span className="block text-sm font-semibold text-ink">{(lang === 'fr' && e.title_fr) || e.title}</span>
                              <span className="block text-[11px] text-muted">{e.date_precision === 'year' ? e.start_date.slice(0, 4) : e.date_precision === 'month' ? e.start_date.slice(0, 7) : e.start_date}{e.end_date && ` → ${e.end_date}`} · {e.scope} · {CATEGORY_LABELS[e.category]?.[lang] ?? e.category}</span>
                            </span>
                            <span className="flex shrink-0 items-center gap-1.5">
                              {e.origin === 'user_import' && <Chip className="border-accent/40 bg-accent-soft text-accent-ink">{lang === 'fr' ? 'Importé' : 'Imported'}</Chip>}
                              {st && <Chip className={cx('border-2', st.style)}>{st[lang]}</Chip>}
                            </span>
                          </button>
                          {expanded && (
                            <div className="mt-2 space-y-1.5 border-t border-line pt-2 text-sm text-ink-2">
                              <p>{e.description}</p>
                              <p className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
                                <span className="font-mono">{e.id}</span>
                                <span>{lang === 'fr' ? 'précision' : 'precision'}: {e.date_precision}</span>
                                <span>{e.verification === 'source_link_checked' ? (lang === 'fr' ? 'lien vérifié' : 'link checked') : (lang === 'fr' ? 'source citée (lien non vérifié automatiquement)' : 'source cited (link not auto-checked)')}</span>
                                {!e.source_url && e.source_name && <span>{lang === 'fr' ? 'source : document importé' : 'source: imported document'} « {e.source_name} »</span>}
                                {e.source_url && <a href={e.source_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-info underline">{e.source_name ?? 'source'}<ExternalLink className="size-3" /></a>}
                              </p>
                              {e.tags.length > 0 && <p className="flex flex-wrap gap-1">{e.tags.map((tg) => <Chip key={tg} className="border-line bg-paper text-muted">{tg}</Chip>)}</p>}
                            </div>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                </div>
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
