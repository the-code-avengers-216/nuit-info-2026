import { useEffect, useRef, useState } from 'react'
import { api, apiUrl, type Block, type RunInfo, type StepInfo } from './api'

export interface LiveRun {
  runId: string
  status: RunInfo['status']
  intent: string | null
  steps: StepInfo[]
  isMock: boolean
  provider: string
  model: string | null
  tokens: { prompt: number; completion: number }
  durationMs?: number
  blocks?: Block[]
  error?: string
}

/** Subscribes to the server-sent events of a run. Every status shown comes from the backend runner. */
export function useRunEvents(runId: string | null, onFinal?: (run: LiveRun) => void): LiveRun | null {
  const [run, setRun] = useState<LiveRun | null>(null)
  const finalRef = useRef(onFinal)
  finalRef.current = onFinal

  useEffect(() => {
    if (!runId) { setRun(null); return }
    let closed = false
    let state: LiveRun = { runId, status: 'processing', intent: null, steps: [], isMock: true, provider: '', model: null,
      tokens: { prompt: 0, completion: 0 } }
    setRun(state)
    const source = new EventSource(apiUrl(`/api/runs/${runId}/events`))
    const update = (patch: Partial<LiveRun>) => { state = { ...state, ...patch }; if (!closed) setRun(state) }
    const upsertStep = (step: StepInfo) => {
      const steps = [...state.steps]
      const i = steps.findIndex((s) => s.id === step.id)
      if (i >= 0) steps[i] = step; else steps.push(step)
      steps.sort((a, b) => a.position - b.position)
      update({ steps })
    }
    source.addEventListener('run_started', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      update({ isMock: d.is_mock, provider: d.provider, model: d.model })
    })
    source.addEventListener('plan', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      const known = new Map(state.steps.map((s) => [s.id, s]))
      update({ intent: d.intent, steps: (d.steps as StepInfo[]).map((s) => known.get(s.id) ?? s) })
    })
    source.addEventListener('step_started', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      const existing = state.steps.find((s) => s.id === d.step_id)
      if (existing) upsertStep({ ...existing, status: 'processing' })
      else upsertStep({ id: d.step_id, position: state.steps.length, agent: d.agent, agent_name: d.agent, task: d.task,
        label: d.task, status: 'processing', mode: null, summary: '', warnings: [], error: null, prompt_tokens: 0,
        completion_tokens: 0, started_at: null, finished_at: null })
    })
    const done = (e: Event) => upsertStep(JSON.parse((e as MessageEvent).data).step)
    source.addEventListener('step_completed', done)
    source.addEventListener('step_failed', done)
    source.addEventListener('final', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      update({ status: d.status, tokens: d.tokens ?? state.tokens, durationMs: d.duration_ms, blocks: d.blocks, error: d.error })
      source.close()
      finalRef.current?.(state)
    })
    source.addEventListener('snapshot', (e) => {
      const r: RunInfo = JSON.parse((e as MessageEvent).data).run
      update(fromRunInfo(r))
      source.close()
      if (r.status !== 'processing') finalRef.current?.(state)
    })
    source.onerror = () => {
      // Connection lost: fall back to the persisted state of the run.
      source.close()
      api.run(runId).then((r) => { update(fromRunInfo(r)); if (r.status !== 'processing') finalRef.current?.(state) }).catch(() => {})
    }
    return () => { closed = true; source.close() }
  }, [runId])

  return run
}

export function fromRunInfo(r: RunInfo): Partial<LiveRun> {
  return { status: r.status, intent: r.intent, steps: r.steps, isMock: r.is_mock, provider: r.provider, model: r.model,
    tokens: { prompt: r.prompt_tokens, completion: r.completion_tokens }, durationMs: r.result?.duration_ms, error: r.error ?? undefined }
}
