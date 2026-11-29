import { useCallback, useEffect, useRef, useState } from 'react'
import { request } from './api'
import type { Run } from './types'

type HistoryBatch = { runs: Run[]; cursor: number }
type HistoryPage = HistoryBatch & { next_cursor: string | null }

function mergeRuns(previous: Run[], incoming: Run[]): Run[] {
  const byId = new Map(previous.map(run => [run.run_id, run]))
  let changed = false
  for (const run of incoming) {
    const existing = byId.get(run.run_id)
    if (existing && (existing.sequence ?? 0) >= (run.sequence ?? 0)) continue
    byId.set(run.run_id, run)
    changed = true
  }
  if (!changed) return previous
  return [...byId.values()].sort((a, b) =>
    Date.parse(b.created_at) - Date.parse(a.created_at) || b.run_id.localeCompare(a.run_id))
}

export function useRunHistory() {
  const [runs, setRuns] = useState<Run[]>([])
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [loadingOlder, setLoadingOlder] = useState(false)
  const loading = useRef(false)
  const merge = useCallback((incoming: Run[]) => setRuns(previous => mergeRuns(previous, incoming)), [])

  useEffect(() => {
    let disposed = false
    let initialized = false
    let cursor = 0
    let timer = 0
    let socket: WebSocket | null = null

    const accept = (batch: HistoryBatch) => {
      merge(batch.runs)
      cursor = Math.max(cursor, batch.cursor)
      setError('')
    }

    async function connect() {
      try {
        if (!initialized) {
          const page = await request<HistoryPage>('/run-history')
          if (disposed) return
          accept(page)
          setNextCursor(page.next_cursor)
          initialized = true
        } else {
          const batch = await request<HistoryBatch>(`/run-history/updates?after_seq=${cursor}`)
          if (disposed) return
          accept(batch)
        }
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
        const connection = new WebSocket(`${protocol}//${window.location.host}/api/run-history/updates?after_seq=${cursor}`)
        socket = connection
        connection.onmessage = event => {
          if (disposed) return
          try { accept(JSON.parse(event.data) as HistoryBatch) } catch { connection.close() }
        }
        connection.onerror = () => connection.close()
        connection.onclose = () => {
          if (!disposed) timer = window.setTimeout(connect, 1500)
        }
      } catch {
        if (!disposed) {
          setError('Run history is temporarily unavailable.')
          timer = window.setTimeout(connect, 2000)
        }
      }
    }

    void connect()
    return () => {
      disposed = true
      window.clearTimeout(timer)
      socket?.close()
    }
  }, [merge])

  const loadOlder = useCallback(async () => {
    if (!nextCursor || loading.current) return
    loading.current = true
    setLoadingOlder(true)
    try {
      const page = await request<HistoryPage>(`/run-history?before=${encodeURIComponent(nextCursor)}`)
      merge(page.runs)
      setNextCursor(page.next_cursor)
      setError('')
    } catch {
      setError('Could not load older runs. Try again.')
    } finally {
      loading.current = false
      setLoadingOlder(false)
    }
  }, [merge, nextCursor])

  return { runs, merge, loadOlder, loadingOlder, hasOlderRuns: nextCursor !== null, error }
}
