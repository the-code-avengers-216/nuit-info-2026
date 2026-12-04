import { useEffect, useState, type ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { BookOpenText, Bot, LayoutDashboard, MessagesSquare, ScrollText, Settings, ServerCrash, Sparkles, Zap } from 'lucide-react'
import { useApp } from '../lib/app-context'
import { useI18n, type Key } from '../lib/i18n'
import { Button, cx } from './ui'

const NAV: { to: string; icon: typeof LayoutDashboard; key: Key }[] = [
  { to: '/', icon: LayoutDashboard, key: 'nav.dashboard' },
  { to: '/workspace', icon: MessagesSquare, key: 'nav.workspace' },
  { to: '/knowledge', icon: BookOpenText, key: 'nav.knowledge' },
  { to: '/reports', icon: ScrollText, key: 'nav.reports' },
  { to: '/agents', icon: Bot, key: 'nav.agents' },
  { to: '/settings', icon: Settings, key: 'nav.settings' },
]

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2">
      <svg viewBox="0 0 64 64" className="size-8 shrink-0" aria-hidden>
        <rect width="64" height="64" rx="14" fill="#F6F3EC" />
        <path d="M18 14h17l11 11v25H18z" fill="#121826" />
        <path d="M35 14v11h11" fill="#3c465c" />
        <circle cx="25" cy="38" r="4" fill="#E8875A" /><circle cx="39" cy="38" r="4" fill="#6CC49A" /><circle cx="32" cy="27" r="4" fill="#7FA8D6" />
        <path d="M25 38l7-11 7 11" stroke="#F6F3EC" strokeWidth="2" fill="none" />
      </svg>
      {!compact && <span className="font-display text-xl font-semibold tracking-tight text-paper">DocAgent</span>}
    </div>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const { t, lang, setLang } = useI18n()
  const { health } = useApp()
  return (
    <div className="flex h-full min-h-0 overflow-clip">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:m-2 focus:rounded focus:bg-card focus:p-2">Skip to content</a>
      <nav className="flex w-[68px] shrink-0 flex-col items-center gap-1 bg-ink py-4 lg:w-56 lg:items-stretch lg:px-3" aria-label="Main">
        <div className="mb-6 px-1 lg:px-2"><span className="lg:hidden"><Logo compact /></span><span className="hidden lg:block"><Logo /></span></div>
        {NAV.map(({ to, icon: Icon, key }) => (
          <NavLink key={to} to={to} end={to === '/'} title={t(key)}
            className={({ isActive }) => cx('group flex items-center gap-3 rounded-lg px-2.5 py-2 text-sm transition-colors',
              isActive ? 'bg-paper/10 text-paper' : 'text-paper/60 hover:bg-paper/5 hover:text-paper')}>
            <Icon className="size-[18px] shrink-0" /><span className="hidden lg:inline">{t(key)}</span>
          </NavLink>
        ))}
        <div className="mt-auto flex flex-col items-center gap-3 lg:items-stretch">
          {health && (
            <div className={cx('rounded-lg border px-2 py-2 text-[11px] leading-tight lg:px-3',
              health.llm.is_mock ? 'border-pending/40 text-[#f3c77b]' : 'border-verify/50 text-[#8fd6b0]')}
              title={health.llm.is_mock ? t('mode.demo') : `${health.llm.provider} · ${health.llm.model}`}>
              <div className="flex items-center gap-1.5 font-semibold">
                {health.llm.is_mock ? <Sparkles className="size-3.5" /> : <Zap className="size-3.5" />}
                <span className="hidden lg:inline">{health.llm.is_mock ? t('mode.demo.short') : t('mode.live')}</span>
              </div>
              {!health.llm.is_mock && <div className="mt-0.5 hidden truncate font-mono text-paper/60 lg:block">{health.llm.model}</div>}
            </div>
          )}
          <div className="flex overflow-hidden rounded-lg border border-paper/15 text-xs" role="group" aria-label="Language">
            {(['fr', 'en'] as const).map((l) => (
              <button key={l} onClick={() => setLang(l)} aria-pressed={lang === l}
                className={cx('flex-1 px-2 py-1.5 uppercase', lang === l ? 'bg-paper text-ink' : 'text-paper/60 hover:text-paper')}>{l}</button>
            ))}
          </div>
        </div>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <EnvBadge />
        {health?.llm.is_mock && (
          <div className="flex items-center gap-2 border-b border-pending/30 bg-pending-soft px-4 py-1.5 text-xs text-[#6e4a10]" role="status">
            <Sparkles className="size-3.5" /><strong>{t('mode.demo')}</strong>
            <span className="hidden md:inline">— {lang === 'fr'
              ? 'les résultats proviennent de règles déterministes et d’heuristiques, signalées sur chaque étape.'
              : 'results come from deterministic rules and heuristics, labelled on every step.'}</span>
          </div>
        )}
        <main id="main" className="min-h-0 flex-1 overflow-clip">{children}</main>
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
  return <p className="bg-[#ffd84d] px-4 py-1 text-center text-xs font-semibold text-ink" role="status">Environnement {label}</p>
}

export function OfflineScreen() {
  const { t } = useI18n()
  const { refreshHealth } = useApp()
  const [busy, setBusy] = useState(false)
  return (
    <div className="grain flex h-full items-center justify-center p-6">
      <div className="max-w-lg rounded-2xl border border-line bg-card p-8 shadow-sm">
        <ServerCrash className="mb-4 size-10 text-conflict" />
        <h1 className="font-display text-2xl font-semibold">{t('offline.title')}</h1>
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
