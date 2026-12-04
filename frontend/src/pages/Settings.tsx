import { useEffect, useState } from 'react'
import { CheckCircle2, PlugZap, ShieldCheck, XCircle } from 'lucide-react'
import { api, ApiError } from '../lib/api'
import { useApp } from '../lib/app-context'
import { useI18n } from '../lib/i18n'
import { Alert, Button, Card, Chip, Eyebrow, Spinner, cx } from '../components/ui'

interface ModelRow { id: string; owned_by?: string | null; active?: boolean | null; context_window?: number | null }

export default function SettingsPage() {
  const { t, lang, setLang } = useI18n()
  const { health, refreshHealth } = useApp()
  const [test, setTest] = useState<any>(null)
  const [testing, setTesting] = useState(false)
  const [models, setModels] = useState<{ models: ModelRow[]; configured_model: string | null; configured_model_available?: boolean } | null>(null)
  const [modelsError, setModelsError] = useState<string | null>(null)
  const [loadingModels, setLoadingModels] = useState(false)
  const [privacy, setPrivacy] = useState<any>(null)
  const [kb, setKb] = useState<any>(null)

  useEffect(() => {
    api.privacy().then(setPrivacy).catch(() => {})
    api.kbStats().then(setKb).catch(() => {})
  }, [])

  const llm = health?.llm
  const row = (k: string, v: React.ReactNode) => (
    <div className="flex items-start justify-between gap-4 border-b border-line py-2 text-sm last:border-0"><span className="text-muted">{k}</span><span className="text-right font-mono text-xs text-ink-2">{v}</span></div>
  )

  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-6 px-6 py-8">
        <div>
          <Eyebrow>{t('nav.settings')}</Eyebrow>
          <h1 className="font-display text-3xl font-semibold">{t('set.title')}</h1>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <Card className="p-5">
            <h2 className="mb-3 flex items-center gap-2 font-display text-lg font-semibold"><PlugZap className="size-5" />{t('set.llm')}</h2>
            {llm && (
              <>
                {llm.is_mock && <div className="mb-3"><Alert>{t('mode.demo')}</Alert></div>}
                {row('provider', llm.provider)}
                {row('model', llm.model ?? '—')}
                {row('base_url', llm.base_url ?? '—')}
                {row('API key', llm.configured ? (lang === 'fr' ? 'configurée (jamais exposée)' : 'configured (never exposed)') : (lang === 'fr' ? 'absente' : 'missing'))}
                {llm.notes.length > 0 && <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-ink-3">{llm.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
              </>
            )}
            <div className="mt-4 flex flex-wrap gap-2">
              <Button variant="primary" disabled={testing} onClick={async () => {
                setTesting(true)
                try { setTest(await api.llmTest()) } catch (e) { setTest({ ok: false, error: e instanceof ApiError ? e.message : String(e) }) } finally { setTesting(false); refreshHealth() }
              }}>{testing ? <Spinner /> : <PlugZap className="size-4" />}{t('set.test')}</Button>
              <Button variant="outline" disabled={loadingModels || llm?.is_mock} onClick={async () => {
                setLoadingModels(true); setModelsError(null)
                try { setModels(await api.llmModels()) } catch (e) { setModelsError(e instanceof ApiError ? e.message : String(e)) } finally { setLoadingModels(false) }
              }}>{loadingModels && <Spinner />}{t('set.load_models')}</Button>
            </div>
            {test && (
              <div className={cx('mt-3 rounded-lg border px-3 py-2 text-sm', test.ok ? 'border-verify/40 bg-verify-soft text-verify' : 'border-conflict/40 bg-conflict-soft text-conflict-ink')}>
                <p className="flex items-center gap-1.5 font-semibold">{test.ok ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />}
                  {test.ok ? (lang === 'fr' ? 'Connexion réussie' : 'Connection successful') : (lang === 'fr' ? 'Échec du test' : 'Test failed')}</p>
                {test.error && <p className="text-xs">{test.error}{test.code && <span className="font-mono"> ({test.code})</span>}</p>}
                {test.ok && <p className="font-mono text-xs">{test.model} · {test.latency_ms ?? '?'} ms{test.usage && ` · ${test.usage.total_tokens ?? 0} tok`}</p>}
              </div>
            )}
            {modelsError && <div className="mt-3"><Alert tone="error">{modelsError}</Alert></div>}
            {models && (
              <div className="mt-3">
                <p className="mb-1 text-xs text-muted">{t('set.models')} ({models.models.length})
                  {models.configured_model && models.configured_model_available === false && <span className="ml-1 text-conflict">— {lang === 'fr' ? 'le modèle configuré n’est pas dans la liste' : 'the configured model is not listed'}</span>}</p>
                <ul className="scroll-thin max-h-56 space-y-0.5 overflow-y-auto rounded-lg border border-line bg-paper p-2 font-mono text-xs">
                  {models.models.map((m) => (
                    <li key={m.id} className={cx('flex justify-between gap-2', m.id === models.configured_model && 'font-semibold text-verify')}>
                      <span>{m.id}{m.active === false && ' (inactive)'}</span><span className="text-muted">{m.context_window ? `${m.context_window.toLocaleString()} ctx` : ''}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 font-display text-lg font-semibold">{t('set.config')}</h2>
            <p className="mb-2 text-sm text-ink-3">{lang === 'fr'
              ? 'Les secrets ne se saisissent jamais dans le navigateur. Renseignez-les dans backend/.env (ou les variables d’environnement de l’hébergeur), puis redémarrez le serveur.'
              : 'Secrets are never entered in the browser. Set them in backend/.env (or your host’s environment variables), then restart the server.'}</p>
            <pre className="overflow-x-auto rounded-lg bg-ink p-3 font-mono text-[12px] leading-relaxed text-paper">{`LLM_PROVIDER=groq
GROQ_API_KEY=<your key from console.groq.com>
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_MODEL=<a model id listed by "List models">
LLM_TIMEOUT_S=45
LLM_MAX_RETRIES=3
DOCUMENT_RETENTION_HOURS=72`}</pre>
            <p className="mt-2 text-xs text-muted">{lang === 'fr' ? 'Voir docs/GROQ_SETUP.md pour le détail.' : 'See docs/GROQ_SETUP.md for details.'}</p>
            <div className="mt-4">
              <p className="mb-1 text-xs font-medium text-ink-3">{t('set.language')}</p>
              <div className="flex gap-1">
                {(['fr', 'en'] as const).map((l) => (
                  <button key={l} onClick={() => setLang(l)} aria-pressed={lang === l}
                    className={cx('h-8 rounded-lg border px-3 text-sm', lang === l ? 'border-ink bg-ink text-paper' : 'border-line bg-paper')}>{l === 'fr' ? 'Français' : 'English'}</button>
                ))}
              </div>
            </div>
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 flex items-center gap-2 font-display text-lg font-semibold"><ShieldCheck className="size-5" />{t('set.privacy')}</h2>
            {privacy && (
              <>
                {row(lang === 'fr' ? 'Rétention des documents' : 'Document retention', `${privacy.document_retention_hours} h`)}
                {row(lang === 'fr' ? 'Fichiers originaux stockés' : 'Original files stored', privacy.original_files_stored ? 'oui' : (lang === 'fr' ? 'non (supprimés après extraction)' : 'no (deleted after extraction)'))}
                {row(lang === 'fr' ? 'Index vectoriel' : 'Vector index', privacy.vector_store)}
                {row(lang === 'fr' ? 'Taille max. import' : 'Max upload size', `${privacy.max_upload_mb} MB`)}
                {row(lang === 'fr' ? 'Données envoyées à un tiers' : 'Data sent to a third party', privacy.data_leaves_server ? privacy.provider : (lang === 'fr' ? 'non (mode démo)' : 'no (demo mode)'))}
                {row('Zero Data Retention', privacy.provider_zero_data_retention ? (lang === 'fr' ? 'déclarée activée' : 'declared enabled') : (lang === 'fr' ? 'non déclarée' : 'not declared'))}
                <p className="mb-1 mt-4 text-xs font-medium text-ink-3">{lang === 'fr' ? 'À vérifier avant une mise en production :' : 'To verify before production:'}</p>
                <ul className="list-disc space-y-1 pl-5 text-xs text-ink-3">{privacy.checklist.map((c: string) => <li key={c}>{c}</li>)}</ul>
                <p className="mt-3 text-[11px] text-muted">{lang === 'fr'
                  ? 'Proposer une API ne garantit pas la conformité RGPD : celle-ci dépend du contrat (DPA), des transferts et de votre usage.'
                  : 'Offering an API does not guarantee GDPR compliance: it depends on the contract (DPA), transfers and your use.'}</p>
              </>
            )}
          </Card>

          <Card className="p-5">
            <h2 className="mb-3 font-display text-lg font-semibold">{t('set.retrieval')}</h2>
            {health && (
              <>
                {row(lang === 'fr' ? 'Mode de recherche' : 'Retrieval mode', <Chip className={health.retrieval.mode === 'hybrid' ? 'border-verify/40 bg-verify-soft text-verify' : 'border-pending/40 bg-pending-soft text-pending'}>{health.retrieval.mode === 'hybrid' ? 'BM25 + embeddings (RRF)' : 'BM25'}</Chip>)}
                {row('Embeddings', health.retrieval.embeddings)}
                {health.retrieval.error && row('error', health.retrieval.error)}
                {row(lang === 'fr' ? 'Enregistrements indexés' : 'Indexed records', health.retrieval.kb_indexed)}
                {row(lang === 'fr' ? 'Enregistrements chargés / rejetés' : 'Records loaded / rejected', `${health.knowledge_base.records} / ${health.knowledge_base.rejected}`)}
              </>
            )}
            {kb && (
              <div className="mt-3 grid grid-cols-2 gap-1 text-xs">
                {Object.entries(kb.by_status as Record<string, number>).map(([k, v]) => <div key={k} className="flex justify-between rounded bg-paper px-2 py-1"><span className="text-muted">{k}</span><span className="font-mono">{v}</span></div>)}
              </div>
            )}
            <p className="mt-3 text-[11px] text-muted">{lang === 'fr'
              ? 'Les faits documentés s’arrêtent à mi-2026 ; au-delà, seuls des événements programmés, annonces, prévisions, scénarios ou hypothèses sont acceptés par le chargeur.'
              : 'Documented facts stop at mid-2026; beyond that, the loader only accepts scheduled events, announcements, forecasts, scenarios or hypotheses.'}</p>
          </Card>
        </div>
      </div>
    </div>
  )
}
