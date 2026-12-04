// Minimal, safe Markdown renderer: builds React elements (never injects HTML), renders citation markers
// [K:EVT-…] / [D:…] as provenance chips and optionally marks AI-written paragraphs (no citation).
import { Fragment } from 'react'
import { BookOpenCheck, FileText, Sparkles } from 'lucide-react'
import { cx } from './ui'

const INLINE = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`|\[(?:K|D):[^\]\s]+\]|<https?:\/\/[^>\s]+>|https?:\/\/[^\s)]+)/g

export function Inline({ text, onCite }: { text: string; onCite?: (id: string) => void }) {
  const parts = text.split(INLINE)
  return (
    <>
      {parts.map((p, i) => {
        if (!p) return null
        if (p.startsWith('**') && p.endsWith('**')) return <strong key={i}>{p.slice(2, -2)}</strong>
        if (p.startsWith('`') && p.endsWith('`')) return <code key={i} className="rounded bg-paper-2 px-1 font-mono text-[0.85em]">{p.slice(1, -1)}</code>
        if ((p.startsWith('*') && p.endsWith('*')) || (p.startsWith('_') && p.endsWith('_') && p.length > 2))
          return <em key={i}>{p.slice(1, -1)}</em>
        const cite = p.match(/^\[(K|D):([^\]]+)\]$/)
        if (cite) {
          const kb = cite[1] === 'K'
          return (
            <button key={i} type="button" onClick={() => onCite?.(cite[2])}
              className={cx('mx-0.5 inline-flex translate-y-[-1px] items-center gap-0.5 rounded border px-1 align-middle font-mono text-[10px] leading-4',
                kb ? 'border-ag-knowledge/40 bg-verify-soft text-ag-knowledge' : 'border-ag-analysis/40 bg-info-soft text-ag-analysis')}
              title={kb ? 'Knowledge base record' : 'Document'}>
              {kb ? <BookOpenCheck className="size-2.5" /> : <FileText className="size-2.5" />}{cite[2].replace(/^EVT-/, '')}
            </button>
          )
        }
        const url = p.match(/^<?(https?:\/\/[^>\s]+)>?$/)
        if (url) return <a key={i} href={url[1]} target="_blank" rel="noreferrer noopener" className="break-all text-info underline decoration-info/30 underline-offset-2">{url[1]}</a>
        return <Fragment key={i}>{p}</Fragment>
      })}
    </>
  )
}

interface Block { kind: 'h' | 'p' | 'ul' | 'ol' | 'table' | 'hr'; level?: number; text?: string; items?: string[]; rows?: string[][]; offset: number }

export function parseBlocks(md: string): Block[] {
  const blocks: Block[] = []
  const lines = md.split('\n')
  let offset = 0
  let i = 0
  const pos: number[] = []
  for (const l of lines) { pos.push(offset); offset += l.length + 1 }
  while (i < lines.length) {
    const line = lines[i]
    const s = line.trim()
    if (!s) { i++; continue }
    const h = s.match(/^(#{1,6})\s+(.*)$/)
    if (h) { blocks.push({ kind: 'h', level: h[1].length, text: h[2], offset: pos[i] }); i++; continue }
    if (/^(-{3,}|\*{3,})$/.test(s)) { blocks.push({ kind: 'hr', offset: pos[i] }); i++; continue }
    if (s.startsWith('|')) {
      const rows: string[][] = []
      const start = pos[i]
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        const cells = lines[i].trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim())
        if (!cells.every((c) => /^:?-{3,}:?$/.test(c))) rows.push(cells)
        i++
      }
      blocks.push({ kind: 'table', rows, offset: start }); continue
    }
    if (/^[-*•]\s+/.test(s) || /^\d+[.)]\s+/.test(s)) {
      const ordered = /^\d+[.)]\s+/.test(s)
      const items: string[] = []
      const start = pos[i]
      while (i < lines.length && (ordered ? /^\d+[.)]\s+/ : /^[-*•]\s+/).test(lines[i].trim())) {
        items.push(lines[i].trim().replace(ordered ? /^\d+[.)]\s+/ : /^[-*•]\s+/, '')); i++
      }
      blocks.push({ kind: ordered ? 'ol' : 'ul', items, offset: start }); continue
    }
    const start = pos[i]
    const para: string[] = []
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|[-*•]\s|\d+[.)]\s|\|)/.test(lines[i].trim())) { para.push(lines[i].trim()); i++ }
    blocks.push({ kind: 'p', text: para.join(' '), offset: start })
  }
  return blocks
}

export function Markdown({ text, className, markAi = false, onCite, sectionIds }:
  { text: string; className?: string; markAi?: boolean; onCite?: (id: string) => void; sectionIds?: Map<number, string> }) {
  const blocks = parseBlocks(text)
  const hasCitations = /\[(K|D):/.test(text)
  return (
    <div className={cx('space-y-3 leading-relaxed text-[15px] text-ink-2', className)}>
      {blocks.map((b, i) => {
        const id = sectionIds?.get(b.offset)
        switch (b.kind) {
          case 'h': {
            const cls = b.level === 1 ? 'font-display text-3xl font-semibold text-ink mt-2'
              : b.level === 2 ? 'font-display text-xl font-semibold text-ink mt-6 pb-1 border-b border-line'
              : 'font-semibold text-ink mt-4'
            return <div key={i} id={id} className={cx(cls, 'scroll-mt-24')} role="heading" aria-level={b.level}><Inline text={b.text!} onCite={onCite} /></div>
          }
          case 'hr': return <hr key={i} className="border-line" />
          case 'ul': case 'ol': {
            const Tag = b.kind === 'ul' ? 'ul' : 'ol'
            return <Tag key={i} className={cx('space-y-1 pl-5', b.kind === 'ul' ? 'list-disc marker:text-line-2' : 'list-decimal')}>
              {b.items!.map((it, j) => <li key={j}><Inline text={it} onCite={onCite} /></li>)}
            </Tag>
          }
          case 'table': return (
            <div key={i} className="overflow-x-auto"><table className="w-full border-collapse text-sm">
              <tbody>{b.rows!.map((r, j) => <tr key={j} className={j === 0 ? 'bg-paper-2 font-semibold' : ''}>
                {r.map((c, k) => <td key={k} className="border border-line px-2 py-1"><Inline text={c} onCite={onCite} /></td>)}</tr>)}</tbody>
            </table></div>
          )
          default: {
            const ai = markAi && hasCitations && !/\[(K|D):/.test(b.text!) && !b.text!.startsWith('_')
            return (
              <p key={i} className={cx(ai && 'relative pl-3 before:absolute before:left-0 before:top-1 before:bottom-1 before:w-[3px] before:rounded before:bg-ag-writing/50')}
                title={ai ? 'AI-written (no source)' : undefined}>
                {ai && <Sparkles className="mr-1 inline size-3 -translate-y-px text-ag-writing" aria-label="AI" />}
                <Inline text={b.text!} onCite={onCite} />
              </p>
            )
          }
        }
      })}
    </div>
  )
}
