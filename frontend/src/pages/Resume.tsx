import { useRef, useState } from 'react'
import { Check, Copy, Download, FileUp, History, Lightbulb, Sparkles } from 'lucide-react'
import { api, ApiError, type ResumeResult } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { Markdown } from '../components/Markdown'
import { Alert, Button, Chip, Eyebrow, ModeTag, Spinner, cx } from '../components/ui'

const PRESENT = 2026
const QUICK_YEARS = [2008, 2015, 2022, 2035, 2045]

/** Test a CV against a year: the CV rewritten in that year's format, its anachronisms, and recommendations. */
export default function Resume() {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [year, setYear] = useState(2010)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ResumeResult | null>(null)
  const [showOriginal, setShowOriginal] = useState(false)
  const [copied, setCopied] = useState(false)
  const validYear = Number.isInteger(year) && year >= 2006 && year <= 2046

  async function run() {
    if (!file || !validYear) return
    setBusy(true); setError(null); setResult(null)
    try {
      setResult(await api.adaptResume(file, year, lang))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally { setBusy(false) }
  }

  function download(r: ResumeResult) {
    const blob = new Blob([r.resume], { type: 'text/markdown;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${r.document.replace(/\.[^.]+$/, '')}-${r.year}.md`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  const imagined = result?.era === 'imagined'
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-6 py-8">
        <Eyebrow>{fr ? 'Outil séparé du chat' : 'Separate from the chat'}</Eyebrow>
        <h1 className="font-display text-3xl font-semibold">{fr ? 'Tester mon CV dans le temps' : 'Test my CV across time'}</h1>
        <p className="mt-1 max-w-2xl text-sm text-ink-3">
          {fr ? 'Importez votre CV et choisissez une année entre 2006 et 2046 : DocAgent le réécrit au format de cette année, signale ce qui n’existait pas encore et propose des recommandations. Votre CV n’est pas conservé.'
            : 'Upload your CV and pick a year between 2006 and 2046: DocAgent rewrites it in that year’s format, flags what did not exist yet and suggests improvements. Your CV is not stored.'}
        </p>

        {/* form */}
        <div className="mt-5 grid gap-4 rounded-xl border border-line bg-card p-4 md:grid-cols-[1fr_auto]">
          <div>
            <input ref={input} type="file" accept=".pdf,.docx,.txt,.md" className="hidden"
              onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); e.target.value = '' }} />
            <button type="button" onClick={() => input.current?.click()}
              className="flex w-full items-center gap-3 rounded-lg border-2 border-dashed border-line-2 bg-paper px-4 py-3 text-left hover:border-ink">
              <FileUp className="size-5 shrink-0 text-accent" />
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium text-ink">{file ? file.name : (fr ? 'Choisir mon CV' : 'Choose my CV')}</span>
                <span className="block text-xs text-muted">PDF, DOCX, TXT, Markdown</span>
              </span>
            </button>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
              <label htmlFor="cv-year" className="text-muted">{fr ? 'Année' : 'Year'}</label>
              <input id="cv-year" type="number" min={2006} max={2046} value={year} onChange={(e) => setYear(Number(e.target.value))}
                className={cx('h-9 w-24 rounded-lg border bg-paper px-2 font-mono', validYear ? 'border-line' : 'border-conflict')} />
              {QUICK_YEARS.map((y) => (
                <button key={y} type="button" onClick={() => setYear(y)} aria-pressed={year === y}
                  className={cx('rounded-full border px-2.5 py-0.5 text-xs', year === y ? 'border-ink bg-ink text-paper'
                    : y > PRESENT ? 'border-dashed border-line-2 bg-paper text-ink-3' : 'border-line bg-paper text-ink-3')}>{y}</button>
              ))}
              {year > PRESENT && validYear && <span className="text-xs text-pending-ink">{fr ? 'Année future : format imaginé' : 'Future year: imagined format'}</span>}
            </div>
          </div>
          <Button variant="primary" className="self-end" onClick={run} disabled={!file || !validYear || busy}>
            {busy ? <Spinner className="size-4" /> : <Sparkles className="size-4" />}
            {busy ? (fr ? 'Adaptation en cours…' : 'Adapting…') : (fr ? `Adapter à ${validYear ? year : '…'}` : `Adapt to ${validYear ? year : '…'}`)}
          </Button>
        </div>

        {error && <div className="mt-4"><Alert tone="error">{error}</Alert></div>}

        {result && (
          <div className="mt-6 grid gap-5 lg:grid-cols-[1fr_300px]">
            {/* adapted CV */}
            <section className={cx('rounded-xl border-2 bg-card', imagined ? 'border-dashed border-line-2' : 'border-line')}>
              <div className={cx('flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5', imagined && 'hatched')}>
                <div className="flex flex-wrap items-center gap-2">
                  <History className="size-4 text-accent" />
                  <span className="text-sm font-semibold text-ink">{fr ? `Votre CV en ${result.year}` : `Your CV in ${result.year}`}</span>
                  <Chip className={cx('border-2 border-ink text-ink', imagined ? 'border-dashed bg-card' : 'bg-paper')}>{result.format.name}</Chip>
                  <ModeTag mode={result.mode} />
                </div>
                <div className="flex items-center gap-1">
                  <Button size="sm" variant="ghost" aria-pressed={showOriginal} onClick={() => setShowOriginal(!showOriginal)}>
                    {showOriginal ? (fr ? 'Voir la version adaptée' : 'Show adapted') : (fr ? 'Voir l’original' : 'Show original')}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={async () => {
                    try { await navigator.clipboard.writeText(result.resume); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* refused */ }
                  }}>{copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}{copied ? (fr ? 'Copié' : 'Copied') : (fr ? 'Copier' : 'Copy')}</Button>
                  <Button size="sm" variant="outline" onClick={() => download(result)}><Download className="size-3.5" />.md</Button>
                </div>
              </div>
              <div className="px-5 py-4">
                {result.warnings.map((w, i) => <div key={i} className="mb-3"><Alert tone="warn">{w}</Alert></div>)}
                {result.note && <p className="mb-3 text-xs italic text-ink-3">{result.note}</p>}
                {showOriginal
                  ? <pre className="whitespace-pre-wrap font-sans text-sm text-ink-2">{result.original}</pre>
                  : <Markdown text={result.resume} className="text-sm" />}
              </div>
            </section>

            {/* side: format, anachronisms, recommendations, year context */}
            <aside className="space-y-4">
              <div className="rounded-xl border border-line bg-card p-4">
                <p className="mb-2 text-xs font-semibold text-ink-2">{fr ? `Le format de ${result.year}` : `The ${result.year} format`}</p>
                <ul className="list-disc space-y-1 pl-4 text-xs text-ink-3">{result.format.conventions.map((c, i) => <li key={i}>{c}</li>)}</ul>
              </div>
              {result.anachronisms.length > 0 && (
                <div className="rounded-xl border border-conflict/30 bg-card p-4">
                  <p className="mb-2 text-xs font-semibold text-conflict-ink">{fr ? `N’existait pas encore en ${result.year}` : `Did not exist yet in ${result.year}`}</p>
                  <ul className="space-y-1.5 text-xs text-ink-2">
                    {result.anachronisms.map((a, i) => (
                      <li key={i}><del className="tc">{a.original}</del>{a.period && a.period !== '—' && <> → <ins className="tc">{a.period}</ins></>}
                        {a.why && <span className="block text-[11px] text-muted">{a.why}</span>}</li>
                    ))}
                  </ul>
                </div>
              )}
              <details className="group rounded-xl border border-line bg-card p-4" open>
                <summary className="flex cursor-pointer list-none items-center gap-2 text-xs font-semibold text-ink-2">
                  <Lightbulb className="size-4 text-accent" />{fr ? 'Recommandations' : 'Recommendations'} ({result.recommendations.length})
                </summary>
                <ul className="mt-2 space-y-2">
                  {result.recommendations.map((r, i) => (
                    <li key={i} className="text-xs">
                      <span className={cx('mr-1.5 inline-block size-2 rounded-full align-middle', r.priority === 'high' ? 'bg-conflict' : r.priority === 'medium' ? 'bg-pending' : 'bg-line-2')} aria-hidden />
                      <span className="font-medium text-ink">{r.title}</span>
                      {r.detail && <span className="block pl-3.5 text-ink-3">{r.detail}</span>}
                    </li>
                  ))}
                </ul>
              </details>
              {result.records.length > 0 && (
                <div className="rounded-xl border border-line bg-card p-4">
                  <p className="mb-2 text-xs font-semibold text-ink-2">{fr ? `Repères ${result.year} (base de connaissances)` : `${result.year} landmarks (knowledge base)`}</p>
                  <ul className="flex flex-wrap gap-1.5">
                    {result.records.map((e) => (
                      <li key={e.id} title={`${e.id} · ${e.date}`} className={cx('rounded-full border px-2.5 py-0.5 text-[11px] text-ink-3',
                        e.status === 'documented_fact' ? 'border-line bg-paper' : 'hatched border-dashed border-line-2')}>
                        {(fr && e.title_fr) || e.title}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </aside>
          </div>
        )}
      </div>
    </div>
  )
}
