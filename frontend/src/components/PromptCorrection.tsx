import { useState } from 'react'
import { Check, PenLine, Undo2, Wand2 } from 'lucide-react'
import type { PromptCheck } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { Button, Card, DiffText, ModeTag } from './ui'

/** Shows the user's original request next to the Writing agent's suggestion. The user always decides. */
export function PromptCorrectionCard({ check, onDecision }:
  { check: PromptCheck; onDecision: (text: string, decision: 'accepted' | 'rejected' | 'edited') => void }) {
  const { t } = useI18n()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(check.suggestion)
  return (
    <Card className="animate-fade-up overflow-hidden border-ag-writing/40">
      <div className="flex items-center justify-between gap-2 bg-[#f4effb] px-4 py-2.5">
        <div className="flex items-center gap-2 text-sm font-semibold text-ag-writing"><Wand2 className="size-4" />{t('pc.title')}</div>
        <ModeTag mode={check.mode} />
      </div>
      <div className="space-y-3 p-4">
        <p className="text-xs text-muted">{t('pc.sub')}</p>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="rounded-lg border border-line bg-paper p-3">
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-muted">{t('pc.original')}</p>
            <p className="text-sm text-ink-2">{check.original}</p>
          </div>
          <div className="rounded-lg border border-ag-writing/30 bg-card p-3">
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-ag-writing">{t('pc.suggested')}</p>
            {editing
              ? <textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={3} autoFocus
                  className="w-full resize-y rounded-md border border-line bg-paper p-2 text-sm focus:outline-none" />
              : <p className="text-sm"><DiffText ops={check.diff} /></p>}
          </div>
        </div>
        {check.explanation && <p className="text-xs text-ink-3"><strong>{check.issues.length}</strong> · {check.explanation}</p>}
        <div className="flex flex-wrap gap-2">
          {editing ? (
            <Button variant="primary" onClick={() => onDecision(draft.trim(), draft.trim() === check.suggestion ? 'accepted' : 'edited')} disabled={!draft.trim()}>
              <Check className="size-4" />{t('pc.use_edited')}
            </Button>
          ) : (
            <>
              <Button variant="accept" onClick={() => onDecision(check.suggestion, 'accepted')}><Check className="size-4" />{t('pc.accept')}</Button>
              <Button variant="outline" onClick={() => setEditing(true)}><PenLine className="size-4" />{t('pc.edit')}</Button>
            </>
          )}
          <Button variant="ghost" onClick={() => onDecision(check.original, 'rejected')}><Undo2 className="size-4" />{t('pc.reject')}</Button>
        </div>
      </div>
    </Card>
  )
}
