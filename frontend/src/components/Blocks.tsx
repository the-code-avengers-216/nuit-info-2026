import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowRight, BookOpenCheck, CalendarDays, Check, CheckCircle2, ChevronDown, ClipboardPaste, Copy,
  ExternalLink, FilePlus2, FileText, FileUp, Hash, History, ListChecks, Percent, ScrollText, ShieldAlert, ShieldCheck, Users,
  Wallet } from 'lucide-react'
import type { AnalysisDoc, Block, ChangesetSummary, Entities, Issue, Passage, PeriodRewrite, RetrievedEvent, Review, YearStyle } from '../lib/api'
import { CATEGORY_LABELS, KB_STATUS, agentMeta } from '../lib/agents'
import { useI18n } from '../lib/i18n'
import { Markdown } from './Markdown'
import { Button, Card, Chip, DiffText, ModeTag, ProvenanceTag, VerificationTag, cx } from './ui'

function Header({ icon, title, provenance, extra }: { icon: React.ReactNode; title: string; provenance?: string; extra?: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-2.5">
      <div className="flex items-center gap-2 text-sm font-semibold text-ink">{icon}{title}</div>
      <div className="flex items-center gap-1.5">{extra}{provenance && <ProvenanceTag provenance={provenance} />}</div>
    </div>
  )
}

export function BlockView({ block }: { block: Block }) {
  switch (block.type) {
    case 'text': return <TextBlock text={block.text} provenance={block.provenance} />
    case 'analysis': return <AnalysisBlock docs={block.documents} />
    case 'entities': return <EntitiesBlock docs={block.documents} />
    case 'issues': return <IssuesBlock items={block.items} claims={block.claims} />
    case 'changesets': return <ChangesetsBlock items={block.items} />
    case 'knowledge': return block.compact ? <SourcesBlock events={block.events} /> : <KnowledgeBlock events={block.events} mode={block.retrieval_mode} />
    case 'action': return <ActionBlock question={block.question} />
    case 'period_rewrite': return <PeriodRewriteBlock block={block} />
    case 'year_style': return <YearStyleBlock block={block} />
    case 'passages': return <PassagesBlock items={block.items} />
    case 'report': return <ReportBlock block={block} />
    case 'warnings': return <WarningsBlock items={block.items} />
    case 'error': return <Card className="border-conflict/40 bg-conflict-soft p-3 text-sm text-conflict">{block.text}</Card>
    default: return null
  }
}

function TextBlock({ text, provenance }: { text: string; provenance: string }) {
  return (
    <div className="relative">
      <Markdown text={text} className="text-[15px]" />
      <div className="mt-2"><ProvenanceTag provenance={provenance} /></div>
    </div>
  )
}

function AnalysisBlock({ docs }: { docs: AnalysisDoc[] }) {
  const { t } = useI18n()
  return (
    <>
      {docs.map((d) => (
        <Card key={d.document_id}>
          <Header icon={<FileText className="size-4 text-ag-analysis" />} title={`${t('blk.analysis')} — ${d.name}`} provenance="document"
            extra={<Chip className="border-line bg-paper text-ink-3">{d.document_type}</Chip>} />
          <div className="grid gap-4 p-4 md:grid-cols-[1fr_220px]">
            <div className="space-y-3">
              {d.summary && <p className="text-sm leading-relaxed text-ink-2">{d.summary}</p>}
              {d.summary_method && <p className="text-[11px] italic text-muted">{t('blk.extractive')}</p>}
              {d.key_points?.length > 0 && (
                <div>
                  <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">{t('blk.key_points')}</p>
                  <ul className="space-y-1.5">
                    {d.key_points.map((k, i) => (
                      <li key={i} className="flex gap-2 text-sm text-ink-2"><span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-ag-analysis" />{k}</li>
                    ))}
                  </ul>
                </div>
              )}
              {d.incomplete?.length > 0 && (
                <div>
                  <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">{t('blk.gaps')}</p>
                  <ul className="space-y-1">{d.incomplete.slice(0, 6).map((g, i) => (
                    <li key={i} className="flex gap-2 text-xs text-pending"><AlertTriangle className="mt-0.5 size-3 shrink-0" />{g.detail}</li>
                  ))}</ul>
                </div>
              )}
            </div>
            <div>
              <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">{t('blk.structure')}</p>
              <ol className="space-y-1 border-l border-line pl-3 text-xs text-ink-3">
                {d.sections.filter((s) => s.level > 0).slice(0, 14).map((s) => (
                  <li key={s.id} style={{ paddingLeft: (s.level - 1) * 8 }} className="flex justify-between gap-2">
                    <span className="truncate">{s.title}</span><span className="font-mono text-muted">{s.words}</span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </Card>
      ))}
    </>
  )
}

function EntitiesBlock({ docs }: { docs: { document_id: string; name: string; entities: Entities }[] }) {
  const { t } = useI18n()
  const groups = (e: Entities) => [
    { icon: <CalendarDays className="size-3.5" />, label: 'Dates', items: e.dates.map((d) => d.text) },
    { icon: <Wallet className="size-3.5" />, label: 'Montants / Amounts', items: e.amounts.map((a) => a.text) },
    { icon: <Percent className="size-3.5" />, label: '%', items: e.percentages.map((p) => p.text) },
    { icon: <Hash className="size-3.5" />, label: 'Chiffres / Figures', items: e.figures.map((f) => f.text) },
    { icon: <Users className="size-3.5" />, label: 'Noms / Names', items: [...e.names.map((n) => n.text), ...e.acronyms.map((a) => a.text)] },
  ]
  return (
    <>
      {docs.map((d) => (
        <Card key={d.document_id}>
          <Header icon={<ListChecks className="size-4 text-ag-analysis" />} title={`${t('blk.entities')} — ${d.name}`} provenance="document" />
          <div className="grid gap-3 p-4 sm:grid-cols-2">
            {groups(d.entities).map((g) => (
              <div key={g.label}>
                <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-ink-3">{g.icon}{g.label} <span className="font-mono text-muted">({g.items.length})</span></p>
                <div className="flex flex-wrap gap-1">
                  {[...new Set(g.items)].slice(0, 24).map((x) => <Chip key={x} className="border-line bg-paper font-mono text-ink-2">{x}</Chip>)}
                  {g.items.length === 0 && <span className="text-xs text-muted">—</span>}
                </div>
              </div>
            ))}
          </div>
        </Card>
      ))}
    </>
  )
}

export function IssueItem({ issue }: { issue: Issue }) {
  const { t } = useI18n()
  const verified = issue.status === 'verified_kb'
  return (
    <li className={cx('rounded-lg border p-3', verified ? 'border-verify/25 bg-verify-soft/40' :
      issue.severity === 'high' ? 'border-conflict/30 bg-conflict-soft/30' : 'border-line bg-paper/60')}>
      <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
        <VerificationTag status={issue.status} />
        <Chip className="border-line bg-card font-mono text-ink-3">{issue.type.replace(/_/g, ' ')}</Chip>
        {issue.detector === 'llm' ? <ModeTag mode="llm" /> : <ModeTag mode="deterministic" />}
        {issue.location?.document_name && <span className="text-[11px] text-muted">{issue.location.document_name}</span>}
      </div>
      <blockquote className="border-l-2 border-line-2 pl-2 text-sm italic text-ink-2">« {issue.quote} »</blockquote>
      {issue.related && (
        <div className="mt-1.5">
          <p className="text-[11px] font-semibold text-muted">{t('blk.related')}{issue.related.document_name ? ` (${issue.related.document_name})` : ''} :</p>
          <blockquote className="border-l-2 border-conflict/40 pl-2 text-sm italic text-ink-2">« {issue.related.quote} »</blockquote>
        </div>
      )}
      <p className="mt-1.5 text-sm text-ink-3">{issue.reason}</p>
      {!verified && (
        issue.suggestion
          ? <p className="mt-1 text-sm"><span className="font-semibold text-verify">{t('blk.suggestion')} :</span> <ins className="tc">{issue.suggestion}</ins></p>
          : <p className="mt-1 text-xs text-muted">{t('blk.no_suggestion')}</p>
      )}
      {issue.evidence && issue.evidence.length > 0 && (
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {issue.evidence.map((e) => (
            <a key={e.id} href={e.source_url ?? undefined} target="_blank" rel="noreferrer noopener"
              className="inline-flex items-center gap-1 rounded border border-ag-knowledge/30 bg-verify-soft px-1.5 py-0.5 text-[11px] text-ag-knowledge hover:underline">
              <BookOpenCheck className="size-3" />{e.id} · {e.date} · {e.source_name}{e.source_url && <ExternalLink className="size-2.5" />}
            </a>
          ))}
        </div>
      )}
    </li>
  )
}

function IssuesBlock({ items, claims = false }: { items: Issue[]; claims?: boolean }) {
  const { t, lang } = useI18n()
  const problems = items.filter((i) => i.status !== 'verified_kb')
  const verified = items.filter((i) => i.status === 'verified_kb')
  const [showVerified, setShowVerified] = useState(false)
  const title = claims ? (lang === 'fr' ? 'Vérification de vos affirmations' : 'Check of your statements') : t('blk.issues')
  return (
    <Card>
      <Header icon={<ShieldAlert className="size-4 text-ag-consistency" />} title={`${title} (${problems.length})`} provenance="verification"
        extra={verified.length > 0 && <Chip className="border-verify/40 bg-verify-soft text-verify"><ShieldCheck className="size-3" />{verified.length} {t('blk.verified')}</Chip>} />
      <ul className="space-y-2 p-3">
        {problems.map((i) => <IssueItem key={i.id} issue={i} />)}
        {showVerified && verified.map((i) => <IssueItem key={i.id} issue={i} />)}
      </ul>
      {verified.length > 0 && (
        <button className="w-full border-t border-line px-4 py-2 text-left text-xs text-verify hover:bg-paper" onClick={() => setShowVerified(!showVerified)}>
          {showVerified ? '−' : '+'} {lang === 'fr' ? 'Afficher les affirmations vérifiées' : 'Show verified statements'} ({verified.length})
        </button>
      )}
    </Card>
  )
}

function ChangesetsBlock({ items }: { items: ChangesetSummary[] }) {
  const { t, lang } = useI18n()
  return (
    <>
      {items.map((cs) => {
        const meta = agentMeta(cs.agent)
        return (
          <Card key={cs.id} className="overflow-hidden">
            <Header icon={<meta.icon className="size-4" style={{ color: meta.color }} />} title={`${cs.title} — ${cs.total}`} provenance="ai_generated"
              extra={<ModeTag mode={cs.mode} />} />
            <div className="space-y-2 p-4">
              <p className="text-xs text-muted">{cs.document_name} · {meta.name[lang]}</p>
              <ul className="space-y-1.5">
                {(cs.preview ?? []).slice(0, 4).map((c) => (
                  <li key={c.id} className="rounded-md bg-paper px-2.5 py-1.5 text-sm">
                    {c.kind === 'generated'
                      ? <span className="text-ink-3">+ {c.suggested_text.replace(/\n+/g, ' ').slice(0, 140)}…</span>
                      : <DiffText ops={c.diff} />}
                    {c.explanation && c.kind !== 'generated' && <span className="ml-2 text-[11px] text-muted">— {c.explanation}</span>}
                  </li>
                ))}
              </ul>
              <div className="flex items-center justify-between pt-1">
                <span className="text-xs text-muted">{lang === 'fr' ? 'Rien n’est appliqué sans votre validation.' : 'Nothing is applied without your approval.'}</span>
                <Link to={`/documents/${cs.document_id}?cs=${cs.id}`}><Button variant="primary" size="sm">{t('blk.review')} <ArrowRight className="size-3.5" /></Button></Link>
              </div>
            </div>
          </Card>
        )
      })}
    </>
  )
}

export function EventRow({ e }: { e: RetrievedEvent }) {
  const { lang } = useI18n()
  const st = KB_STATUS[e.status ?? ""] ?? KB_STATUS.documented_fact
  return (
    <li className="flex gap-3 py-2">
      <span className="w-16 shrink-0 pt-0.5 font-mono text-xs text-muted">{e.date_precision === 'year' ? e.date?.slice(0, 4) : e.date?.slice(0, e.date_precision === 'month' ? 7 : 10)}</span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-ink">{lang === 'fr' && e.title_fr ? e.title_fr : e.title}</p>
        <p className="line-clamp-2 text-xs text-ink-3">{e.description}</p>
        <div className="mt-1 flex flex-wrap items-center gap-1.5">
          <Chip className={cx('border', st.style)}>{st[lang]}</Chip>
          <Chip className="border-line bg-paper text-ink-3">{(CATEGORY_LABELS[e.category] ?? { fr: e.category, en: e.category })[lang]}</Chip>
          <span className="text-[11px] text-muted">{e.scope}</span>
          {e.source_url && <a href={e.source_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-0.5 text-[11px] text-info hover:underline">{e.source_name}<ExternalLink className="size-2.5" /></a>}
          <span className="font-mono text-[10px] text-muted">{e.id}</span>
        </div>
      </div>
    </li>
  )
}

function KnowledgeBlock({ events, mode }: { events: RetrievedEvent[]; mode?: string }) {
  const { t } = useI18n()
  const sorted = [...events].sort((a, b) => (a.date ?? '').localeCompare(b.date ?? ''))
  return (
    <Card>
      <Header icon={<BookOpenCheck className="size-4 text-ag-knowledge" />} title={`${t('blk.knowledge')} (${events.length})`} provenance="knowledge_base"
        extra={mode && <Chip className="border-line bg-paper font-mono text-ink-3">{mode}</Chip>} />
      <ul className="divide-y divide-line px-4">{sorted.map((e) => <EventRow key={e.id} e={e} />)}</ul>
    </Card>
  )
}

/** Sources of a direct answer: only the records actually used, folded by default. */
function SourcesBlock({ events }: { events: RetrievedEvent[] }) {
  const { lang } = useI18n()
  const sorted = [...events].sort((a, b) => (a.date ?? '').localeCompare(b.date ?? ''))
  return (
    <details className="group rounded-[14px] border border-line bg-card">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-2 text-xs font-medium text-ink-3 hover:text-ink">
        <BookOpenCheck className="size-3.5 text-ag-knowledge" />
        {lang === 'fr' ? 'Sources' : 'Sources'} ({events.length})
        <ChevronDown className="ml-auto size-3.5 transition-transform group-open:rotate-180" />
      </summary>
      <ul className="divide-y divide-line border-t border-line px-4">{sorted.map((e) => <EventRow key={e.id} e={e} />)}</ul>
    </details>
  )
}

/** Offered when the sources cannot answer: add a document, then ask again. The chat page performs the action. */
function ActionBlock({ question }: { question: string }) {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const fire = (action: 'upload' | 'paste') =>
    window.dispatchEvent(new CustomEvent('docagent:action', { detail: { action, question } }))
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-[14px] border-2 border-dashed border-accent/60 bg-accent-soft/50 px-4 py-3">
      <FilePlus2 className="size-4 text-accent" />
      <p className="mr-auto text-sm text-accent-ink">{fr ? 'Enrichir mes sources avec un document' : 'Enrich my sources with a document'}</p>
      <Button variant="primary" size="sm" className="rounded-full" onClick={() => fire('upload')}>
        <FileUp className="size-3.5" />{fr ? 'Importer un document' : 'Upload a document'}
      </Button>
      <Button variant="outline" size="sm" className="rounded-full" onClick={() => fire('paste')}>
        <ClipboardPaste className="size-3.5" />{fr ? 'Coller un texte' : 'Paste text'}
      </Button>
    </div>
  )
}

/** The same text, in the words of another year. Past = solid, imagined future = dashed and hatched (Open Space rule). */
function PeriodRewriteBlock({ block }: { block: PeriodRewrite }) {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const [showDiff, setShowDiff] = useState(false)
  const [copied, setCopied] = useState(false)
  const imagined = block.era === 'imagined'
  const eraLabel = imagined ? (fr ? 'Futur imaginé' : 'Imagined future') : block.era === 'present'
    ? (fr ? 'Présent' : 'Present') : (fr ? 'Passé réel' : 'Real past')
  return (
    <Card className={cx('overflow-hidden', imagined && 'border-dashed border-2 border-line-2')}>
      <Header icon={<History className="size-4 text-accent" />} title={fr ? `Comme en ${block.year}` : `As in ${block.year}`}
        provenance={block.mode === 'llm' ? 'ai_generated' : 'template'}
        extra={<>
          <Chip className={cx('border-2 border-ink text-ink', imagined ? 'hatched border-dashed bg-card' : 'bg-paper')}>{eraLabel}</Chip>
          {block.style && <Chip className="border border-line bg-card text-ink-2" title={block.style.description}>{block.style.label}</Chip>}
          <ModeTag mode={block.mode} />
        </>} />
      <div className="space-y-3 p-4">
        <div className={cx('rounded-lg border border-line px-4 py-3', imagined ? 'hatched' : 'bg-paper')}>
          <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-ink">
            {showDiff ? <DiffText ops={block.diff} /> : block.rewritten}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" className="rounded-full" aria-pressed={showDiff} onClick={() => setShowDiff(!showDiff)}>
            {showDiff ? (fr ? 'Masquer les changements' : 'Hide changes') : (fr ? 'Voir les changements' : 'Show changes')}
          </Button>
          <Button variant="ghost" size="sm" className="rounded-full" onClick={async () => {
            try { await navigator.clipboard.writeText(block.rewritten); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* clipboard refused */ }
          }}>
            {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}{copied ? (fr ? 'Copié' : 'Copied') : (fr ? 'Copier' : 'Copy')}
          </Button>
          <span className="text-[11px] text-muted">
            {block.source === 'message' ? (fr ? 'Texte de votre message' : 'Text from your message') : block.source}
            {block.truncated && (fr ? ' · début du document' : ' · start of the document')}
          </span>
        </div>
        {block.vocabulary.length > 0 && (
          <div>
            <p className="mb-1.5 text-xs font-semibold text-muted">{fr ? 'Mots de l’époque' : 'Words of the time'}</p>
            <ul className="space-y-1">
              {block.vocabulary.map((v, i) => (
                <li key={i} className="text-sm text-ink-2">
                  <del className="tc">{v.original}</del> → <ins className="tc">{v.period}</ins>
                  {v.why && <span className="ml-1.5 text-xs text-muted">— {v.why}</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
        {block.context_events.length > 0 && (
          <div>
            <p className="mb-1.5 text-xs font-semibold text-muted">{fr ? `Repères de ${block.year}` : `${block.year} at a glance`}</p>
            <ul className="flex flex-wrap gap-1.5">
              {block.context_events.map((e) => (
                <li key={e.id} title={`${e.id} · ${e.source_name ?? ''}`}
                  className={cx('rounded-full border px-2.5 py-0.5 text-[11px] text-ink-3', e.status === 'documented_fact' ? 'border-line bg-paper' : 'hatched border-dashed border-line-2')}>
                  {(fr && e.title_fr) || e.title}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  )
}

function CopyButton({ text }: { text: string }) {
  const { lang } = useI18n()
  const [copied, setCopied] = useState(false)
  return (
    <Button variant="ghost" size="sm" className="rounded-full" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* clipboard refused */ }
    }}>
      {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
      {copied ? (lang === 'fr' ? 'Copié' : 'Copied') : (lang === 'fr' ? 'Copier' : 'Copy')}
    </Button>
  )
}

/** "Your question, written in YEAR": the past in a formal register, the imagined future in a light one. */
function YearStyleBlock({ block }: { block: YearStyle }) {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const imagined = block.era === 'imagined'
  return (
    <div className={cx('rounded-xl border px-4 py-3', imagined ? 'hatched border-2 border-dashed border-line-2' : 'border-line bg-paper')}>
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <History className="size-4 text-accent" />
        <p className="text-xs font-semibold text-ink-2">
          {fr ? `Votre question, écrite en ${block.year}, serait :` : `Your question, written in ${block.year}, would be:`}
        </p>
        <Chip className={cx('border-2 border-ink text-ink', imagined ? 'border-dashed bg-card' : 'bg-card')} >
          {block.style.label}{imagined ? (fr ? ' · futur imaginé' : ' · imagined future') : ''}
        </Chip>
      </div>
      <p className={cx('text-[15px] leading-relaxed text-ink', !imagined && 'italic')}>« {block.reformulated} »</p>
      <div className="mt-1.5 flex flex-wrap items-center gap-2">
        <span className="text-[11px] text-muted">{block.style.description}</span>
        <CopyButton text={block.reformulated} />
        <ProvenanceTag provenance={block.mode === 'llm' ? 'ai_generated' : 'template'} />
      </div>
    </div>
  )
}

function PassagesBlock({ items }: { items: Passage[] }) {
  const { t } = useI18n()
  return (
    <Card>
      <Header icon={<FileText className="size-4 text-ag-analysis" />} title={t('blk.passages')} provenance="document" />
      <ul className="space-y-2 p-3">
        {items.map((p) => (
          <li key={p.id} className="rounded-lg bg-paper px-3 py-2">
            <p className="mb-1 text-[11px] text-muted"><span className="font-mono">[D:{p.id}]</span> {p.document_name} · {p.section}</p>
            <p className="line-clamp-5 text-sm text-ink-2">{p.text}</p>
          </li>
        ))}
      </ul>
    </Card>
  )
}

export function ReviewBadge({ review }: { review?: Review }) {
  const { lang } = useI18n()
  if (!review) return null
  const map = {
    approved: { fr: 'Approuvé', en: 'Approved', cls: 'border-verify/40 bg-verify-soft text-verify' },
    approved_with_warnings: { fr: 'Approuvé avec réserves', en: 'Approved with warnings', cls: 'border-pending/40 bg-pending-soft text-pending' },
    needs_revision: { fr: 'À réviser', en: 'Needs revision', cls: 'border-conflict/40 bg-conflict-soft text-conflict' },
  }[review.status]
  return <Chip className={map.cls}><CheckCircle2 className="size-3" />{map[lang]}</Chip>
}

function ReportBlock({ block }: { block: Extract<Block, { type: 'report' }> }) {
  const { t, lang } = useI18n()
  return (
    <Card className="overflow-hidden">
      <div className="flex items-start gap-4 bg-ink p-5 text-paper">
        <ScrollText className="mt-1 size-7 shrink-0 text-accent-soft" />
        <div className="min-w-0 flex-1">
          <p className="text-[11px] uppercase tracking-[0.14em] text-paper/60">{t('blk.report')}</p>
          <p className="font-display text-xl font-semibold">{block.title}</p>
          <p className="mt-1 text-xs text-paper/70">{block.sections.length} sections · {block.citations} {lang === 'fr' ? 'références' : 'references'}</p>
        </div>
        <ReviewBadge review={block.review} />
      </div>
      {block.review && block.review.warnings.length > 0 && (
        <ul className="space-y-1 border-b border-line px-5 py-3">
          {block.review.warnings.slice(0, 6).map((w, i) => <li key={i} className="flex gap-2 text-xs text-pending"><AlertTriangle className="mt-0.5 size-3 shrink-0" />{w}</li>)}
        </ul>
      )}
      <div className="flex items-center justify-between px-5 py-3">
        <p className="text-xs text-muted">{lang === 'fr' ? 'Chaque section est une proposition à accepter, refuser ou modifier.' : 'Each section is a proposal to accept, reject or edit.'}</p>
        <Link to={`/documents/${block.document_id}`}><Button variant="primary" size="sm">{t('blk.open_editor')} <ArrowRight className="size-3.5" /></Button></Link>
      </div>
    </Card>
  )
}

function WarningsBlock({ items }: { items: string[] }) {
  const { t } = useI18n()
  return (
    <details className="rounded-xl border border-pending/30 bg-pending-soft/50 px-4 py-2 text-xs text-pending-ink">
      <summary className="cursor-pointer font-semibold">{t('blk.warnings')} ({items.length})</summary>
      <ul className="mt-1.5 list-disc space-y-1 pl-4">{items.map((w, i) => <li key={i}>{w}</li>)}</ul>
    </details>
  )
}
