import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, matchPath, useLocation, useNavigate } from 'react-router-dom'
import { ArrowLeft, BookOpenText, CircleHelp, FileUser, Menu, PanelLeftClose, PanelLeftOpen, ServerCrash, SquarePen, Trash2, X } from 'lucide-react'
import { api } from '../lib/api'
import { useApp } from '../lib/app-context'
import { closeEmbed, isEmbedded, isFramed } from '../lib/embed'
import { useI18n } from '../lib/i18n'
import { Button, cx } from './ui'
import { Welcome, openWelcome } from './Welcome'

const TOOLS = [
  { to: '/knowledge', icon: BookOpenText, label: { fr: 'Base de connaissances', en: 'Knowledge base' } },
  { to: '/resume', icon: FileUser, label: { fr: 'Tester mon CV', en: 'Test my CV' } },
]

/** Wordmark: DocAgent is challenge ch2 of the Open Space, hence the challenge-amber tag. */
export function Logo() {
  return (
    <span className="flex items-center gap-2">
      <span className="rounded-full border-2 border-accent bg-accent-soft px-1.5 text-[11px] font-semibold leading-5 text-accent-ink">ch2</span>
      <span className="text-[15px] font-semibold tracking-tight text-ink">DocAgent</span>
    </span>
  )
}

function IconButton({ title, onClick, children }: { title: string; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" title={title} aria-label={title} onClick={onClick}
      className="flex size-9 shrink-0 items-center justify-center rounded-full text-ink-3 hover:bg-card hover:text-ink">{children}</button>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const { lang } = useI18n()
  const location = useLocation()
  const [open, setOpen] = useState(() => !isEmbedded && localStorage.getItem('docagent.sidebar') !== 'closed')
  const [mobileOpen, setMobileOpen] = useState(false)
  useEffect(() => { setMobileOpen(false) }, [location.pathname])
  const toggle = (value: boolean) => { setOpen(value); localStorage.setItem('docagent.sidebar', value ? 'open' : 'closed') }

  return (
    <div className="flex h-full min-h-0 overflow-clip bg-paper">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:m-2 focus:rounded focus:bg-card focus:p-2">
        {lang === 'fr' ? 'Aller au contenu' : 'Skip to content'}
      </a>
      <aside className={cx('hidden shrink-0 flex-col border-r border-line bg-paper-2 md:flex', open ? 'w-64' : 'w-14')}>
        {open ? <SidebarContent onCollapse={() => toggle(false)} /> : <Rail onExpand={() => toggle(true)} />}
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true">
          <div className="absolute inset-0 bg-ink/30" onClick={() => setMobileOpen(false)} />
          <aside className="relative flex h-full w-72 max-w-[85vw] flex-col border-r border-line bg-paper-2">
            <SidebarContent onCollapse={() => setMobileOpen(false)} mobile />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <EnvBadge />
        <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-3">
          <span className="md:hidden"><IconButton title="Menu" onClick={() => setMobileOpen(true)}><Menu className="size-5" /></IconButton></span>
          <span className="md:hidden"><Logo /></span>
          <ModeChip />
          <Button variant="ghost" size="sm" className="ml-auto rounded-full" onClick={openWelcome}>
            <CircleHelp className="size-3.5" /><span className="hidden sm:inline">{lang === 'fr' ? 'Comment ça marche ?' : 'How it works'}</span>
          </Button>
          {isFramed && (
            <Button variant="outline" size="sm" className="rounded-full" onClick={closeEmbed}>
              <ArrowLeft className="size-3.5" />{lang === 'fr' ? 'Retour à l’Open Space' : 'Back to Open Space'}
            </Button>
          )}
        </header>
        <main id="main" className="min-h-0 flex-1 overflow-clip">{children}</main>
      </div>
      <Welcome />
    </div>
  )
}

/** Always-visible statement of where answers come from: demo rules or a real LLM. */
function ModeChip() {
  const { health } = useApp()
  const { t } = useI18n()
  if (!health) return null
  const mock = health.llm.is_mock
  return (
    <span role="status" title={mock ? t('mode.demo') : `${health.llm.provider} · ${health.llm.model}`}
      className={cx('inline-flex max-w-[60vw] items-center gap-1.5 truncate rounded-full border px-2.5 py-0.5 text-xs font-medium',
        mock ? 'border-pending/50 bg-pending-soft text-pending-ink' : 'border-verify/40 bg-verify-soft text-verify')}>
      <span className={cx('size-1.5 shrink-0 rounded-full', mock ? 'bg-pending' : 'bg-verify')} aria-hidden />
      <span className="truncate">{mock ? t('mode.demo') : `${t('mode.live')} · ${health.llm.model}`}</span>
    </span>
  )
}

function SidebarContent({ onCollapse, mobile = false }: { onCollapse: () => void; mobile?: boolean }) {
  const { lang, setLang } = useI18n()
  const { conversations, refreshConversations } = useApp()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const current = (matchPath('/c/:id', pathname) ?? matchPath('/workspace/:id', pathname))?.params.id
  const fr = lang === 'fr'
  return (
    <>
      <div className="flex h-12 shrink-0 items-center justify-between pl-4 pr-2">
        <Link to="/" aria-label="DocAgent"><Logo /></Link>
        <IconButton title={fr ? 'Fermer le menu' : 'Close sidebar'} onClick={onCollapse}>
          {mobile ? <X className="size-5" /> : <PanelLeftClose className="size-5" />}
        </IconButton>
      </div>
      <div className="px-3 pt-1">
        <button type="button" onClick={() => navigate('/')}
          className="flex w-full items-center gap-2 rounded-full border-2 border-ink bg-card px-3.5 py-2 text-sm font-medium text-ink hover:bg-paper">
          <SquarePen className="size-4" />{fr ? 'Nouvelle conversation' : 'New conversation'}
        </button>
      </div>
      <nav className="mt-3 space-y-0.5 px-2" aria-label={fr ? 'Outils' : 'Tools'}>
        {TOOLS.map(({ to, icon: Icon, label }) => (
          <NavLink key={to} to={to}
            className={({ isActive }) => cx('flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium',
              isActive ? 'bg-card text-ink shadow-[inset_3px_0_0_var(--color-accent)]' : 'text-ink-2 hover:bg-card/70 hover:text-ink')}>
            <Icon className="size-4 shrink-0 text-accent" />{label[lang]}
          </NavLink>
        ))}
      </nav>
      <nav className="scroll-thin mt-4 min-h-0 flex-1 overflow-y-auto px-2" aria-label={fr ? 'Historique' : 'History'}>
        <p className="px-2 pb-1 text-xs font-medium text-muted">{fr ? 'Historique' : 'History'}</p>
        <ul className="space-y-0.5">
          {conversations.map((c) => (
            <li key={c.id} className="group relative">
              <Link to={`/c/${c.id}`} title={c.title} aria-current={c.id === current ? 'page' : undefined}
                className={cx('block truncate rounded-lg py-2 pl-2.5 pr-8 text-sm',
                  c.id === current ? 'bg-card font-medium text-ink' : 'text-ink-3 hover:bg-card/70 hover:text-ink')}>{c.title}</Link>
              <button type="button" title={fr ? 'Supprimer' : 'Delete'} aria-label={`${fr ? 'Supprimer' : 'Delete'} — ${c.title}`}
                onClick={async () => {
                  await api.deleteConversation(c.id).catch(() => {})
                  await refreshConversations()
                  if (c.id === current) navigate('/')
                }}
                className="absolute right-1 top-1/2 -translate-y-1/2 rounded p-1 text-muted opacity-0 hover:text-conflict focus:opacity-100 group-hover:opacity-100">
                <Trash2 className="size-3.5" />
              </button>
            </li>
          ))}
          {conversations.length === 0 && <li className="px-2.5 py-1 text-xs text-muted">{fr ? 'Aucune conversation pour l’instant.' : 'No conversation yet.'}</li>}
        </ul>
      </nav>
      <div className="shrink-0 border-t border-line px-2 py-2">
        <div className="flex items-center justify-between px-2.5">
          <span className="text-xs text-muted">{fr ? 'Langue' : 'Language'}</span>
          <div className="flex overflow-hidden rounded-full border border-line text-xs" role="group" aria-label={fr ? 'Langue' : 'Language'}>
            {(['fr', 'en'] as const).map((l) => (
              <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l}
                className={cx('px-2.5 py-1 uppercase', lang === l ? 'bg-ink text-paper' : 'text-ink-3 hover:text-ink')}>{l}</button>
            ))}
          </div>
        </div>
      </div>
    </>
  )
}

/** Collapsed desktop sidebar: icons only. */
function Rail({ onExpand }: { onExpand: () => void }) {
  const { lang } = useI18n()
  const navigate = useNavigate()
  const fr = lang === 'fr'
  return (
    <div className="flex h-full flex-col items-center gap-1 py-1.5">
      <IconButton title={fr ? 'Ouvrir le menu' : 'Open sidebar'} onClick={onExpand}><PanelLeftOpen className="size-5" /></IconButton>
      <IconButton title={fr ? 'Nouvelle conversation' : 'New conversation'} onClick={() => navigate('/')}><SquarePen className="size-5" /></IconButton>
      <div className="mt-2 flex flex-col items-center gap-1 border-t border-line pt-2">
        {TOOLS.map(({ to, icon: Icon, label }) => (
          <NavLink key={to} to={to} title={label[lang]} aria-label={label[lang]}
            className={({ isActive }) => cx('flex size-9 items-center justify-center rounded-full',
              isActive ? 'bg-card text-ink' : 'text-ink-3 hover:bg-card hover:text-ink')}>
            <Icon className="size-[18px]" />
          </NavLink>
        ))}
      </div>
    </div>
  )
}

/** Banner for non-production deployments, from the site-env.json written by the deploy pipeline. */
function EnvBadge() {
  const [label, setLabel] = useState<string | null>(null)
  useEffect(() => {
    fetch('site-env.json', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((info) => {
      if (info && info.env !== 'prod') setLabel(`${String(info.env).toUpperCase()} · ${String(info.sha).slice(0, 7)}`)
    }).catch(() => {})
  }, [])
  if (!label) return null
  return <p className="bg-accent-soft px-4 py-1 text-center text-xs font-semibold text-accent-ink" role="status">Environnement {label}</p>
}

export function OfflineScreen() {
  const { t } = useI18n()
  const { refreshHealth } = useApp()
  const [busy, setBusy] = useState(false)
  return (
    <div className="flex h-full items-center justify-center bg-paper p-6">
      <div className="max-w-lg rounded-[14px] border border-line bg-card p-8">
        <ServerCrash className="mb-4 size-10 text-conflict" />
        <h1 className="text-2xl font-semibold">{t('offline.title')}</h1>
        <p className="mt-2 text-sm text-ink-3">{t('offline.body')}</p>
        <pre className="mt-4 overflow-x-auto rounded-lg bg-ink p-3 font-mono text-xs text-paper">{`cd backend
python -m venv .venv && .venv/Scripts/activate   # Windows
pip install -r requirements.txt
uvicorn app.main:app --port 8000

# or, from the repository root:
docker compose up --build`}</pre>
        <p className="mt-3 text-xs text-muted">API: <code className="font-mono">{(import.meta.env.VITE_API_BASE_URL as string) || window.location.origin}</code></p>
        <Button variant="primary" className="mt-5" disabled={busy}
          onClick={async () => { setBusy(true); await refreshHealth(); setBusy(false) }}>{t('offline.retry')}</Button>
      </div>
    </div>
  )
}
