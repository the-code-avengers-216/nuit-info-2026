import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, BookOpenText, CheckCircle2, FileUp, FileUser, History, MessageSquare, ShieldCheck, X } from 'lucide-react'
import { AGENTS } from '../lib/agents'
import { useApp } from '../lib/app-context'
import { isEmbedded } from '../lib/embed'
import { useI18n } from '../lib/i18n'
import { Button, cx } from './ui'

const SEEN_KEY = 'docagent.welcome.v1'
export const openWelcome = () => window.dispatchEvent(new CustomEvent('docagent:welcome'))

/** The agents a chat question goes through, in order (the others work on documents and reports). */
const RELAY = [
  { key: 'orchestrator', fr: 'Comprend votre intention (question, vérification, reformulation…) et choisit les agents utiles.',
    en: 'Understands your intent (question, check, rewording…) and picks the agents needed.' },
  { key: 'knowledge', fr: 'Cherche dans la base 2006–2046 et dans vos documents les enregistrements pertinents.',
    en: 'Searches the 2006–2046 base and your documents for the relevant records.' },
  { key: 'consistency', fr: 'Confronte vos affirmations aux sources : dates, faits, événements futurs présentés comme réalisés.',
    en: 'Checks your statements against the sources: dates, facts, future events told as done.' },
  { key: 'writing', fr: 'Rédige la réponse citée et adapte le vocabulaire à l’année évoquée.',
    en: 'Writes the cited answer and adapts the vocabulary to the year in question.' },
] as const

/** Shown on the first visit, and again from "Comment ça marche ?": what DocAgent is for and how it thinks. */
export function Welcome() {
  const { lang } = useI18n()
  const fr = lang === 'fr'
  const { health } = useApp()
  const navigate = useNavigate()
  const [open, setOpen] = useState(() => !isEmbedded && localStorage.getItem(SEEN_KEY) !== 'yes')
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const show = () => setOpen(true)
    window.addEventListener('docagent:welcome', show)
    return () => window.removeEventListener('docagent:welcome', show)
  }, [])
  useEffect(() => {
    if (!open) return
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  function close(to?: string) {
    localStorage.setItem(SEEN_KEY, 'yes')
    setOpen(false)
    if (to) navigate(to)
  }
  if (!open) return null

  const records = health?.knowledge_base.records
  const features = [
    { icon: MessageSquare, title: fr ? 'Répondre avec des sources' : 'Answer with sources',
      text: fr ? 'Posez une question sur 2006–2046 : la réponse s’appuie sur la base de connaissances et cite chaque enregistrement utilisé.'
        : 'Ask about 2006–2046: answers rely on the knowledge base and cite every record used.' },
    { icon: ShieldCheck, title: fr ? 'Vérifier et corriger' : 'Check and correct',
      text: fr ? 'Écrivez une affirmation : les erreurs sont repérées et la bonne information est proposée, preuve à l’appui.'
        : 'Write a statement: errors are spotted and the right information is proposed, with evidence.' },
    { icon: History, title: fr ? 'Parler comme en…' : 'Talk like in…',
      text: fr ? 'Citez une année : votre message est reformulé avec le vocabulaire et le ton de l’époque (soutenu pour le passé, léger pour le futur).'
        : 'Mention a year: your message is reworded with that era’s words and tone (formal past, light future).' },
    { icon: FileUser, title: fr ? 'Tester mon CV' : 'Test my CV',
      text: fr ? 'Votre CV au format d’une année choisie, avec ses anachronismes et des recommandations.'
        : 'Your CV in the format of a chosen year, with its anachronisms and recommendations.' },
  ]
  const steps = fr
    ? ['Importez un document (PDF, DOCX, TXT, Markdown)', 'Les réalisations datées sont extraites : faits de 2006 à 2026, annonces et projets jusqu’à 2046',
      'Chacune est vérifiée contre la base ; une correction est proposée si l’information est fausse', 'Vous intégrez ou écartez chaque élément : rien n’est ajouté sans vous']
    : ['Upload a document (PDF, DOCX, TXT, Markdown)', 'Dated achievements are extracted: facts from 2006 to 2026, announcements and plans up to 2046',
      'Each one is checked against the base; a correction is proposed when it is wrong', 'You add or discard each item: nothing is added without you']

  return (
    <div className="fixed inset-0 z-50 flex justify-center overflow-y-auto bg-ink/40 p-3 sm:p-6"
      role="dialog" aria-modal="true" aria-labelledby="welcome-title" onClick={(e) => { if (e.target === e.currentTarget) close() }}>
      <div className="shadow-pop relative my-auto w-full max-w-3xl rounded-2xl border border-line bg-card">
        <button ref={closeRef} type="button" onClick={() => close()} aria-label={fr ? 'Fermer' : 'Close'}
          className="absolute right-3 top-3 rounded-full p-1.5 text-ink-3 hover:bg-paper hover:text-ink"><X className="size-5" /></button>

        {/* intro */}
        <div className="border-b border-line px-6 pb-5 pt-6 sm:px-8">
          <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-accent">
            <span className="rounded-full border-2 border-accent px-1.5 py-0.5 text-[10px] leading-none">ch2</span>Doc Agent
          </p>
          <h2 id="welcome-title" className="mt-2 font-display text-2xl font-semibold text-ink sm:text-3xl">
            {fr ? 'Un assistant qui raisonne avec une mémoire de 2006 à 2046' : 'An assistant that reasons with a memory from 2006 to 2046'}
          </h2>
          <p className="mt-2 max-w-2xl text-sm text-ink-3">
            {fr ? 'DocAgent répond à vos questions, vérifie vos affirmations et vos documents, et sépare toujours les faits établis de ce qui est seulement prévu ou imaginé.'
              : 'DocAgent answers your questions, checks your statements and documents, and always separates established facts from what is only planned or imagined.'}
            {records !== undefined && <> {fr ? `Sa base compte aujourd’hui ${records} enregistrements sourcés.` : `Its base holds ${records} sourced records today.`}</>}
          </p>
          {/* timeline: solid past, dashed imagined future (charter) */}
          <div className="mt-4 flex items-center gap-2 text-[11px] font-mono text-muted" aria-hidden>
            <span>2006</span>
            <span className="h-1 flex-[20] rounded-full bg-ink" />
            <span className="font-semibold text-ink">2026</span>
            <span className="hatched h-1.5 flex-[20] rounded-full border border-dashed border-line-2" />
            <span>2046</span>
          </div>
          <div className="mt-1 flex justify-between text-[11px] text-muted">
            <span>{fr ? 'Faits documentés' : 'Documented facts'}</span>
            <span>{fr ? 'Prévu, annoncé, imaginé' : 'Planned, announced, imagined'}</span>
          </div>
        </div>

        <div className="space-y-6 px-6 py-5 sm:px-8">
          {/* what it does */}
          <section>
            <h3 className="mb-2 text-sm font-semibold text-ink">{fr ? 'Ce que vous pouvez faire' : 'What you can do'}</h3>
            <div className="grid gap-2 sm:grid-cols-2">
              {features.map(({ icon: Icon, title, text }) => (
                <div key={title} className="rounded-xl border border-line bg-paper p-3">
                  <p className="flex items-center gap-2 text-sm font-medium text-ink"><Icon className="size-4 text-accent" />{title}</p>
                  <p className="mt-1 text-xs text-ink-3">{text}</p>
                </div>
              ))}
            </div>
          </section>

          {/* how the agents think */}
          <section>
            <h3 className="mb-1 text-sm font-semibold text-ink">{fr ? 'L’intelligence des agents' : 'How the agents think'}</h3>
            <p className="mb-3 text-xs text-ink-3">
              {fr ? 'Votre question n’est pas envoyée à un seul modèle : elle passe par une équipe d’agents spécialisés, et vous voyez chaque étape en direct.'
                : 'Your question does not go to a single model: it goes through a team of specialised agents, and you see each step live.'}
            </p>
            <ol className="grid gap-2 sm:grid-cols-4">
              {RELAY.map((step, i) => {
                const key = step.key
                const a = AGENTS.find((x) => x.key === key)!
                const Icon = a.icon
                return (
                  <li key={key} className="relative rounded-xl border border-line bg-card p-3">
                    <span className="flex size-8 items-center justify-center rounded-full border-2" style={{ borderColor: a.color, color: a.color }}><Icon className="size-4" /></span>
                    <p className="mt-2 text-xs font-semibold text-ink">{i + 1}. {a.name[lang]}</p>
                    <p className="mt-0.5 text-[11px] leading-snug text-ink-3">{step[lang]}</p>
                    {i < RELAY.length - 1 && <ArrowRight className="absolute -right-2.5 top-5 z-10 hidden size-4 rounded-full bg-card text-muted sm:block" aria-hidden />}
                  </li>
                )
              })}
            </ol>
          </section>

          {/* enrich the base */}
          <section className="rounded-xl border-2 border-dashed border-line-2 p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-ink"><FileUp className="size-4 text-accent" />
              {fr ? 'Enrichissez la base avec vos documents' : 'Enrich the base with your documents'}</h3>
            <p className="mt-1 text-xs text-ink-3">
              {fr ? 'Un rapport, un article, un bilan d’activité… contient des faits que la base ne connaît pas encore. DocAgent les extrait, les vérifie et vous laisse décider.'
                : 'A report, an article, an activity review… holds facts the base does not know yet. DocAgent extracts them, checks them and lets you decide.'}
            </p>
            <ol className="mt-3 grid gap-2 sm:grid-cols-4">
              {steps.map((s, i) => (
                <li key={i} className="flex gap-2 text-xs text-ink-2">
                  <span className={cx('flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold',
                    i === steps.length - 1 ? 'bg-ink text-paper' : 'border border-line-2 text-ink-3')}>{i + 1}</span>{s}
                </li>
              ))}
            </ol>
          </section>

          {/* guarantees */}
          <ul className="grid gap-1.5 text-xs text-ink-3 sm:grid-cols-2">
            {(fr ? ['Chaque réponse cite ses sources', 'Un événement futur n’est jamais présenté comme un fait',
              'Aucune modification sans votre validation', 'Votre CV n’est jamais conservé']
              : ['Every answer cites its sources', 'A future event is never presented as a fact',
                'No change without your approval', 'Your CV is never stored']).map((g) => (
              <li key={g} className="flex items-start gap-1.5"><CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-verify" />{g}</li>
            ))}
          </ul>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-6 py-4 sm:px-8">
          <Button variant="outline" onClick={() => close('/knowledge')}><BookOpenText className="size-4" />{fr ? 'Explorer la base' : 'Explore the base'}</Button>
          <Button variant="primary" onClick={() => close('/')}><MessageSquare className="size-4" />{fr ? 'Commencer une conversation' : 'Start a conversation'}</Button>
        </div>
      </div>
    </div>
  )
}
