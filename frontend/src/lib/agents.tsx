import { BookOpenCheck, Brain, FileSearch, Network, PenLine, ScrollText, ShieldCheck, type LucideIcon } from 'lucide-react'

export interface AgentMeta { key: string; icon: LucideIcon; color: string; name: { fr: string; en: string }; role?: { fr: string; en: string } }

export const AGENTS: AgentMeta[] = [
  { key: 'orchestrator', icon: Network, color: 'var(--color-ag-orchestrator)', name: { fr: 'Orchestrateur', en: 'Orchestrator' }, role: { fr: 'Comprend la demande, délègue aux agents spécialisés et assemble une réponse cohérente.', en: 'Understands the request, delegates to specialised agents and assembles one coherent answer.' } },
  { key: 'analysis', icon: FileSearch, color: 'var(--color-ag-analysis)', name: { fr: 'Analyse documentaire', en: 'Document Analysis' }, role: { fr: 'Comprend la structure du document, extrait les informations clés et repère les contenus incomplets.', en: 'Understands document structure, extracts key information and detects incomplete content.' } },
  { key: 'knowledge', icon: BookOpenCheck, color: 'var(--color-ag-knowledge)', name: { fr: 'Connaissances & Recherche', en: 'Knowledge & Research' }, role: { fr: 'Interroge la base 2006–2046 et les documents, et renvoie des sources traçables.', en: 'Searches the 2006–2046 knowledge base and the documents, returning traceable sources.' } },
  { key: 'consistency', icon: ShieldCheck, color: 'var(--color-ag-consistency)', name: { fr: 'Cohérence & Vérification', en: 'Consistency & Verification' }, role: { fr: 'Détecte contradictions, dates et chiffres incohérents, informations manquantes ; vérifie contre la base.', en: 'Detects contradictions, inconsistent dates/figures and missing information; verifies against the knowledge base.' } },
  { key: 'writing', icon: PenLine, color: 'var(--color-ag-writing)', name: { fr: 'Rédaction & Correction', en: 'Writing & Correction' }, role: { fr: 'Corrige orthographe et grammaire, reformule, simplifie et adapte le ton sans changer le sens.', en: 'Corrects spelling and grammar, rewrites, simplifies and adapts tone while preserving meaning.' } },
  { key: 'report', icon: ScrollText, color: 'var(--color-ag-report)', name: { fr: 'Génération de rapports', en: 'Report Generation' }, role: { fr: 'Rédige des rapports structurés et sourcés à partir du brief, des documents et de la base.', en: 'Writes structured, cited reports from the brief, the documents and the knowledge base.' } },
  { key: 'final_review', icon: Brain, color: 'var(--color-ag-final_review)', name: { fr: 'Relecture finale', en: 'Final Review' }, role: { fr: 'Vérifie cohérence, sections demandées, références, doublons et affirmations non étayées.', en: 'Checks consistency, requested sections, references, duplicates and unsupported claims.' } },
]

export const agentMeta = (key: string): AgentMeta => AGENTS.find((a) => a.key === key) ?? AGENTS[0]

export const TASK_LABELS: Record<string, { fr: string; en: string }> = {
  'orchestrator.classify': { fr: 'Comprendre la demande', en: 'Understand the request' },
  'orchestrator.plan': { fr: 'Planifier le rapport', en: 'Plan the report' },
  'orchestrator.synthesize': { fr: 'Assembler la réponse', en: 'Assemble the answer' },
  'analysis.analyze': { fr: 'Analyser les documents', en: 'Analyse documents' },
  'knowledge.retrieve': { fr: 'Rechercher les connaissances', en: 'Retrieve knowledge' },
  'consistency.verify': { fr: 'Vérifier la cohérence', en: 'Verify consistency' },
  'consistency.compare': { fr: 'Croiser les documents', en: 'Cross-check documents' },
  'consistency.missing': { fr: 'Repérer les manques', en: 'Find missing information' },
  'consistency.claims': { fr: 'Vérifier vos affirmations', en: 'Check your statements' },
  'writing.correct': { fr: 'Proposer des corrections', en: 'Propose corrections' },
  'writing.rewrite': { fr: 'Reformuler', en: 'Rewrite content' },
  'writing.period': { fr: 'Réécrire avec les mots de l’époque', en: 'Rewrite in the words of the time' },
  'report.generate': { fr: 'Rédiger le rapport', en: 'Write the report' },
  'final_review.review': { fr: 'Relecture finale', en: 'Final quality review' },
}

export const INTENT_LABELS: Record<string, { fr: string; en: string }> = {
  generate_report: { fr: 'Génération de rapport', en: 'Report generation' },
  compare_docs: { fr: 'Comparaison de documents', en: 'Document comparison' },
  contradictions: { fr: 'Détection de contradictions', en: 'Contradiction detection' },
  missing_info: { fr: 'Informations manquantes', en: 'Missing information' },
  correct: { fr: 'Correction', en: 'Correction' },
  rewrite: { fr: 'Reformulation', en: 'Rewriting' },
  extract: { fr: 'Extraction', en: 'Extraction' },
  summarize: { fr: 'Synthèse', en: 'Summary' },
  kb_research: { fr: 'Recherche documentaire', en: 'Knowledge research' },
  qa: { fr: 'Question-réponse', en: 'Question answering' },
  period_rewrite: { fr: 'Réécriture d’époque', en: 'Period rewriting' },
}

export const CATEGORY_LABELS: Record<string, { fr: string; en: string }> = {
  politics: { fr: 'Politique', en: 'Politics' },
  economy: { fr: 'Économie', en: 'Economy' },
  science_technology: { fr: 'Sciences & tech', en: 'Science & tech' },
  artificial_intelligence: { fr: 'Intelligence artificielle', en: 'Artificial intelligence' },
  environment_climate: { fr: 'Environnement & climat', en: 'Environment & climate' },
  health: { fr: 'Santé', en: 'Health' },
  space: { fr: 'Espace', en: 'Space' },
  education: { fr: 'Éducation', en: 'Education' },
  sports: { fr: 'Sports', en: 'Sports' },
  culture_society: { fr: 'Culture & société', en: 'Culture & society' },
  international_organizations: { fr: 'Organisations internationales', en: 'International organisations' },
}

export const KB_STATUS: Record<string, { fr: string; en: string; style: string }> = {
  documented_fact: { fr: 'Fait documenté', en: 'Documented fact', style: 'bg-ink text-paper border-ink' },
  scheduled: { fr: 'Programmé', en: 'Scheduled', style: 'bg-card text-info border-info border-solid' },
  announced: { fr: 'Annoncé', en: 'Announced', style: 'bg-card text-pending border-pending border-dashed' },
  official_forecast: { fr: 'Prévision officielle', en: 'Official forecast', style: 'bg-card text-verify border-verify border-dashed' },
  projection_scenario: { fr: 'Scénario prospectif', en: 'Projection scenario', style: 'bg-card hatched text-ink-2 border-ink-3 border-dotted' },
  hypothetical: { fr: 'Hypothèse', en: 'Hypothetical', style: 'bg-paper-2 hatched text-muted border-line-2 border-dotted' },
}
