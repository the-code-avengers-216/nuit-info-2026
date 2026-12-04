// Typed client for the DocAgent API. The base URL comes from VITE_API_BASE_URL (GitHub Pages build)
// or defaults to the same origin (Docker image / Vite dev proxy).
const BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '').replace(/\/$/, '')

export const apiUrl = (path: string) => `${BASE}${path}`

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(apiUrl(path), init)
  } catch {
    throw new ApiError(0, 'Backend unreachable')
  }
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch { /* not json */ }
    throw new ApiError(res.status, detail)
  }
  return res.json() as Promise<T>
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body),
})

// ------------------------------------------------------------------ types
export type Mode = 'llm' | 'heuristic' | 'deterministic' | 'heuristic_fallback' | 'llm+deterministic' | 'mixed'
export type StepStatus = 'waiting' | 'processing' | 'completed' | 'needs_review' | 'failed'

export interface Health {
  status: string
  version: string
  llm: LlmStatus
  retrieval: { mode: string; embeddings: string; error: string | null; kb_indexed: number }
  knowledge_base: { records: number; rejected: number }
}
export interface LlmStatus {
  provider: string; model: string | null; is_mock: boolean; configured: boolean; base_url: string | null; notes: string[]
}
export interface DocSummary {
  id: string; filename: string; title: string; kind: string; origin: string; size_bytes: number
  status: 'processing' | 'ready' | 'failed'; error: string | null; language: string
  stats: { words?: number; paragraphs?: number; sections?: number; reading_minutes?: number }
  injection_flags: InjectionFlag[]; created_at: string; updated_at: string; expires_at: string | null
  current_version_id: string | null; version_count: number
}
export interface InjectionFlag { type: string; start: number; end: number; excerpt: string }
export interface Section { id: string; level: number; title: string; start: number; body_start: number; end: number; word_count: number }
export interface VersionInfo { id: string; version_no: number; source: string; note: string; created_at: string; length: number }
export interface DocDetail extends DocSummary {
  structure: Section[]; entities: Entities; content: string; current_version: VersionInfo | null
  versions: VersionInfo[]; changesets: ChangesetSummary[]
}
export interface Entities {
  dates: { text: string; iso: string; year?: number }[]
  amounts: { text: string; value: number; currency: string }[]
  percentages: { text: string; value: number }[]
  figures: { text: string; value: number; unit: string }[]
  names: { text: string; count: number }[]
  acronyms: { text: string; count: number }[]
}
export interface DiffOp { op: 'equal' | 'insert' | 'delete'; text: string }
export interface Source {
  type: 'knowledge_base' | 'document'; id: string; title: string; date?: string; date_precision?: string
  status?: string; source_name?: string | null; source_url?: string | null; document_id?: string
}
export interface Change {
  id: string; position: number; kind: string; start: number; end: number; original_text: string
  suggested_text: string; final_text: string | null; explanation: string; sources: Source[]
  verification_status: string | null; status: 'pending' | 'accepted' | 'rejected' | 'edited'; diff: DiffOp[]
  context_before?: string; context_after?: string
}
export interface ChangesetSummary {
  id: string; document_id: string; base_version_id: string; agent: string; title: string; mode: Mode
  status: 'open' | 'applied' | 'discarded'; applied_version_id: string | null; run_id: string | null
  created_at: string; counts: Record<string, number>; total: number; document_name?: string; preview?: Change[]
}
export interface Changeset extends ChangesetSummary {
  changes: Change[]; base_content: string; document_title: string; is_current_base: boolean
}
export interface Issue {
  id: string; type: string; severity: string; detector: string; quote: string; reason: string
  status: 'verified_kb' | 'contradicted_kb' | 'unsupported' | 'needs_review' | 'insufficient_info'
  suggestion: string | null; evidence?: Source[]; values?: string[]
  location?: { document_id: string; document_name?: string; start?: number; end?: number }
  related?: { quote: string; document_id: string; document_name?: string }
}
export interface ImportProposal {
  pid: string; title: string; description: string; date: string; date_precision: 'day' | 'month' | 'year'; year: number
  category: string; scope: string; status: string; quote: string
  verdict: 'new' | 'already_in_kb' | 'incorrect' | 'future_as_fact'; explanation: string; evidence: Source[]
  correction: { title?: string; description?: string; category?: string; date?: string; date_precision?: 'day' | 'month' | 'year'; status?: string } | null
  default_action: 'accept' | 'discard'
}
export interface ImportResult {
  document: string; language: string; proposals: ImportProposal[]; skipped_out_of_range: number; mode: Mode; warnings: string[]
}
export type AcceptItem = Pick<ImportProposal, 'title' | 'description' | 'date' | 'date_precision' | 'category' | 'scope' | 'status'>
export interface ResumeResult {
  document: string; year: number; era: 'past' | 'present' | 'imagined'; language: string
  format: { name: string; conventions: string[]; sections: string[]; advice: string[] }
  style: WritingStyle | null; original: string; resume: string
  anachronisms: { original: string; period: string; why?: string }[]
  recommendations: { title: string; detail: string; priority: string }[]
  records: (Source & { title_fr?: string | null; category: string })[]; note: string; mode: Mode; warnings: string[]
}
export interface KBEvent {
  id: string; title: string; title_fr?: string | null; description: string; category: string; scope: string
  start_date: string; end_date: string | null; date_precision: string; source_name: string | null
  source_url: string | null; status: string; verification: string; tags: string[]; is_fact: boolean; year: number
  origin?: 'curated' | 'user_import'
}
export interface RetrievedEvent extends Source {
  title_fr?: string | null; description: string; category: string; scope: string; score: number
  retrieval: string; matched_from?: string
}
export interface Passage {
  type: 'document'; id: string; document_id: string; document_name: string; section: string; text: string
  score: number; retrieval: string
}
export interface AnalysisDoc {
  document_id: string; name: string; document_type: string; summary: string; key_points: string[]
  sections: { id: string; title: string; level: number; words: number }[]
  incomplete: { type: string; detail: string; section?: string; text?: string }[]
  summary_method?: string; injection_flags?: InjectionFlag[]
}
export interface Review {
  status: 'approved' | 'approved_with_warnings' | 'needs_revision'; warnings: string[]; words: number
  references: number; quality_score?: number
  checks: { check: string; ok: boolean; detail: unknown }[]
}
export type Block =
  | { type: 'text'; provenance: string; text: string }
  | { type: 'analysis'; provenance: string; documents: AnalysisDoc[] }
  | { type: 'entities'; provenance: string; documents: { document_id: string; name: string; entities: Entities }[] }
  | { type: 'issues'; provenance: string; compare: boolean; claims?: boolean; items: Issue[] }
  | { type: 'changesets'; provenance: string; items: ChangesetSummary[] }
  | { type: 'knowledge'; provenance: string; events: RetrievedEvent[]; filters?: Record<string, unknown>; retrieval_mode?: string; compact?: boolean }
  | { type: 'passages'; provenance: string; items: Passage[] }
  | { type: 'report'; provenance: string; report_id: string; document_id: string; title: string; sections: string[]; citations: number; review?: Review }
  | { type: 'warnings'; provenance: string; items: string[] }
  | { type: 'error'; provenance: string; text: string }
  | { type: 'report_brief'; spec: ReportSpec }
  | { type: 'action'; provenance: string; action: 'upload'; question: string }
  | ({ type: 'period_rewrite'; provenance: string } & PeriodRewrite)
  | ({ type: 'year_style'; provenance: string } & YearStyle)

export interface PeriodRewrite {
  year: number; era: 'past' | 'present' | 'imagined'; original: string; rewritten: string; diff: DiffOp[]
  vocabulary: { original: string; period: string; why?: string }[]; context_events: (Source & { title_fr?: string | null })[]
  source: string; truncated: boolean; mode: Mode; style?: WritingStyle | null
}
export interface WritingStyle { key: 'formal' | 'light'; label: string; description: string }
export interface YearStyle {
  year: number; era: 'past' | 'imagined'; style: WritingStyle; original: string; reformulated: string; mode: Mode
}
export interface Message {
  id: string; role: 'user' | 'assistant'; content: string; original_text: string | null
  prompt_decision: string | null; blocks: Block[]; document_ids: string[]; run_id: string | null
  is_mock: boolean; created_at: string
}
export interface Conversation { id: string; title: string; created_at: string; updated_at: string; messages?: Message[] }
export interface StepInfo {
  id: string; position: number; agent: string; agent_name: string; task: string; label: string; status: StepStatus
  mode: Mode | null; summary: string; warnings: string[]; error: string | null; prompt_tokens: number
  completion_tokens: number; started_at: string | null; finished_at: string | null
}
export interface RunInfo {
  id: string; conversation_id: string | null; kind: string; request: string; intent: string | null; language: string
  status: 'processing' | 'completed' | 'needs_review' | 'failed'; document_ids: string[]; provider: string
  model: string | null; is_mock: boolean; prompt_tokens: number; completion_tokens: number; error: string | null
  result: { duration_ms?: number }; started_at: string | null; finished_at: string | null; steps: StepInfo[]
}
export interface PromptCheck {
  original: string; suggestion: string; needs_correction: boolean; explanation: string; issues: string[]
  diff: DiffOp[]; mode: Mode; language: string; warnings: string[]
  year?: number; era?: 'past' | 'present' | 'imagined'; style?: WritingStyle
  vocabulary?: { original: string; period: string; why?: string }[]
}
export interface ReportSpec {
  title: string; subject: string; audience: string; language: 'fr' | 'en'; length: 'short' | 'medium' | 'long'
  style: string; sections: string[]; instructions: string
}
export interface AgentInfo { key: string; name: string; role: string }
export interface Scenario {
  id: string; number: number; action: 'chat' | 'report'; check_prompt?: boolean
  title: Record<string, string>; description: Record<string, string>; prompt: Record<string, string>
  file: { name: string; format: string } | null
  report?: Record<string, { title: string; audience: string; length: 'short' | 'medium' | 'long'; style: string }>
}

// ------------------------------------------------------------------ endpoints
export const api = {
  health: () => request<Health>('/api/health'),
  dashboard: () => request<any>('/api/dashboard'),
  agents: () => request<AgentInfo[]>('/api/agents'),
  privacy: () => request<any>('/api/settings/privacy'),
  llmTest: () => request<any>('/api/llm/test', json('POST')),
  llmModels: () => request<any>('/api/llm/models'),

  conversations: () => request<Conversation[]>('/api/conversations'),
  createConversation: (title?: string) => request<Conversation>('/api/conversations', json('POST', { title })),
  conversation: (id: string) => request<Conversation>(`/api/conversations/${id}`),
  deleteConversation: (id: string) => request<unknown>(`/api/conversations/${id}`, json('DELETE')),
  sendMessage: (id: string, body: { text: string; original_text?: string | null; prompt_decision?: string; document_ids: string[] }) =>
    request<{ message: Message; run_id: string }>(`/api/conversations/${id}/messages`, json('POST', body)),
  checkPrompt: (text: string) => request<PromptCheck>('/api/prompt/check', json('POST', { text })),

  runs: (limit = 30) => request<RunInfo[]>(`/api/runs?limit=${limit}`),
  run: (id: string) => request<RunInfo>(`/api/runs/${id}`),

  documents: () => request<DocSummary[]>('/api/documents'),
  document: (id: string) => request<DocDetail>(`/api/documents/${id}`),
  deleteDocument: (id: string) => request<unknown>(`/api/documents/${id}`, json('DELETE')),
  adaptResume: (file: File, year: number, language: string) => {
    const form = new FormData()
    form.append('file', file); form.append('year', String(year)); form.append('language', language)
    return request<ResumeResult>('/api/resume/adapt', { method: 'POST', body: form })
  },
  kbImport: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<ImportResult>('/api/knowledge/import', { method: 'POST', body: form })
  },
  kbAccept: (document: string, items: AcceptItem[]) => request<{ created: KBEvent[]; rejected: { title: string; reason: string }[]; total: number }>(
    '/api/knowledge/import/accept', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ document, items }) }),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<DocSummary>('/api/documents', { method: 'POST', body: form })
  },
  pasteText: (title: string, content: string) => request<DocSummary>('/api/documents/text', json('POST', { title, content })),
  version: (docId: string, vid: string) => request<{ id: string; version_no: number; content: string; source: string; note: string }>(`/api/documents/${docId}/versions/${vid}`),
  saveVersion: (docId: string, content: string, note: string) => request<DocDetail>(`/api/documents/${docId}/versions`, json('POST', { content, note })),
  restore: (docId: string, vid: string) => request<DocDetail>(`/api/documents/${docId}/restore/${vid}`, json('POST')),
  exportUrl: (docId: string, format: string, versionId?: string) =>
    apiUrl(`/api/documents/${docId}/export?format=${format}${versionId ? `&version_id=${versionId}` : ''}`),

  changeset: (id: string) => request<Changeset>(`/api/changesets/${id}`),
  updateChange: (csId: string, changeId: string, status: string, final_text?: string) =>
    request<Changeset>(`/api/changesets/${csId}/changes/${changeId}`, json('PATCH', { status, final_text })),
  bulk: (csId: string, status: string) => request<Changeset>(`/api/changesets/${csId}/bulk`, json('POST', { status })),
  apply: (csId: string) => request<{ changeset: Changeset; version: { id: string; version_no: number }; document: DocDetail }>(`/api/changesets/${csId}/apply`, json('POST')),
  discard: (csId: string) => request<Changeset>(`/api/changesets/${csId}/discard`, json('POST')),

  kbEvents: (params: URLSearchParams) => request<{ total: number; items: KBEvent[] }>(`/api/knowledge/events?${params}`),
  kbStats: () => request<any>('/api/knowledge/stats'),

  reports: () => request<any[]>('/api/reports'),
  generateReport: (spec: ReportSpec, document_ids: string[]) =>
    request<{ run_id: string; conversation_id: string }>('/api/reports', json('POST', { spec, document_ids })),

  scenarios: () => request<Scenario[]>('/api/demo/scenarios'),
  loadScenario: (id: string) => request<{ scenario: string; documents: DocSummary[] }>(`/api/demo/scenarios/${id}/load`, json('POST')),
}

export async function waitForDocument(id: string, timeoutMs = 60000): Promise<DocSummary> {
  const deadline = Date.now() + timeoutMs
  for (;;) {
    const doc = await api.document(id)
    if (doc.status !== 'processing' || Date.now() > deadline) return doc
    await new Promise((r) => setTimeout(r, 600))
  }
}
