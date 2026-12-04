import { useState } from 'react'
import { Check, History, PenLine, Undo2 } from 'lucide-react'
import type { PromptCheck } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { Button, Card, Chip, DiffText, ModeTag, cx } from './ui'

/** Proposes the user's message in the lexicon and register of the year it is about. The user always decides. */
export function PromptCorrectionCard({ check, onDecision }:
  { check: PromptCheck; onDecision: (text: string, decision: 'accepted' | 'rejected' | 'edited') => void }) {
  const { t, lang } = useI18n()
  const fr = lang === 'fr'
  const imagined = check.era === 'imagined'
  const year = check.year
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(check.suggestion)
  return (
    <Card className={cx('animate-fade-up overflow-hidden', imagined ? 'border-2 border-dashed border-line-2' : 'border-ag-writing/40')}>
      <div className={cx('flex flex-wrap items-center justify-between gap-2 px-4 py-2.5', imagined ? 'hatched' : 'bg-ai-soft')}>
        <div className="flex items-center gap-2 text-sm font-semibold text-ag-writing">
          <History className="size-4" />{year ? (fr ? `Le lexique de ${year}` : `The words of ${year}`) : t('pc.title')}
          {check.style && (
            <Chip className={cx('border-2 border-ink text-ink', imagined ? 'border-dashed bg-card' : 'bg-card')} title={check.style.description}>
              {check.style.label}{imagined ? (fr ? ' · futur imaginé' : ' · imagined future') : ''}
            </Chip>
          )}
        </div>
        <ModeTag mode={check.mode} />
      </div>
      <div className="space-y-3 p-4">
        <p className="text-xs text-muted">{year
          ? (fr ? `Votre demande, reformulée avec le vocabulaire et le ton de ${year}. Rien n’est remplacé sans votre accord.`
            : `Your request, reworded with the vocabulary and tone of ${year}. Nothing is replaced without your consent.`)
          : t('pc.sub')}</p>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="rounded-lg border border-line bg-paper p-3">
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-muted">{t('pc.original')}</p>
            <p className="text-sm text-ink-2">{check.original}</p>
          </div>
          <div className="rounded-lg border border-ag-writing/30 bg-card p-3">
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-ag-writing">{year ? (fr ? `Version ${year}` : `${year} version`) : t('pc.suggested')}</p>
            {editing
              ? <textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={3} autoFocus
                  className="w-full resize-y rounded-md border border-line bg-paper p-2 text-sm focus:outline-none" />
              : <p className="text-sm"><DiffText ops={check.diff} /></p>}
          </div>
        </div>
        {check.explanation && <p className="text-xs text-ink-3">{check.explanation}</p>}
        {check.vocabulary && check.vocabulary.length > 0 && (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
            {check.vocabulary.map((v, i) => (
              <li key={i} title={v.why}><del className="tc">{v.original}</del> → <ins className="tc">{v.period}</ins></li>
            ))}
          </ul>
        )}
        <div className="flex flex-wrap gap-2">
          {editing ? (
            <Button variant="primary" onClick={() => onDecision(draft.trim(), draft.trim() === check.suggestion ? 'accepted' : 'edited')} disabled={!draft.trim()}>
              <Check className="size-4" />{t('pc.use_edited')}
            </Button>
          ) : (
            <>
              <Button variant="accept" onClick={() => onDecision(check.suggestion, 'accepted')}><Check className="size-4" />{year ? (fr ? `Utiliser la version ${year}` : `Use the ${year} version`) : t('pc.accept')}</Button>
              <Button variant="outline" onClick={() => setEditing(true)}><PenLine className="size-4" />{t('pc.edit')}</Button>
            </>
          )}
          <Button variant="ghost" onClick={() => onDecision(check.original, 'rejected')}><Undo2 className="size-4" />{t('pc.reject')}</Button>
        </div>
      </div>
    </Card>
  )
}
