import { useCallback, useEffect, useRef, useState } from 'react'

import { appendRatings, same, type Rating } from '@/lib/ratings'

/** A screen's choices, saved as soon as they settle (plan D13-R): each settled change appends
 * new rows, and the last row per unit is the rating. Navigation flushes first, so nothing a rater
 * chose is lost by leaving a screen. */
export type SaveState =
  | { kind: 'idle' }
  | { kind: 'saving' }
  | { kind: 'saved'; at?: string }
  | { kind: 'error' }

type Draft = Omit<Rating, 'seconds'>

const DEBOUNCE_MS = 600
let current: (() => Promise<boolean>) | null = null

/** Saves the visible screen's pending changes; false when they could not be saved. */
export function flushCurrent(): Promise<boolean> {
  return current ? current() : Promise.resolve(true)
}

export function useAutosave(drafts: Draft[], saved: Record<string, Rating>,
  onStored: (rows: Rating[]) => void) {
  const [started] = useState(() => Date.now())
  const lastAt = drafts.map((d) => saved[d.unit_id]?.created_at).filter(Boolean).sort().at(-1)
  const [state, setState] = useState<SaveState>(lastAt ? { kind: 'saved', at: lastAt } : { kind: 'idle' })
  const pending = drafts.filter((d) => !same(saved[d.unit_id], { ...d, seconds: 0 }))
  const pendingRef = useRef(pending)
  pendingRef.current = pending
  const running = useRef<Promise<boolean> | null>(null)

  const flush = useCallback(async (): Promise<boolean> => {
    if (running.current) await running.current
    const todo = pendingRef.current
    if (!todo.length) return true
    const seconds = Math.round((Date.now() - started) / 1000)
    setState({ kind: 'saving' })
    running.current = appendRatings(todo.map((d) => ({ ...d, seconds })))
      .then((stored) => {
        pendingRef.current = []
        onStored(stored)
        setState({ kind: 'saved', at: stored.at(-1)?.created_at })
        return true
      })
      .catch(() => {
        setState({ kind: 'error' })
        return false
      })
      .finally(() => { running.current = null })
    return running.current
  }, [onStored, started])

  const key = JSON.stringify(pending)
  useEffect(() => {
    if (!pending.length) return
    const t = setTimeout(() => { void flush() }, DEBOUNCE_MS)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  useEffect(() => {
    current = flush
    const retry = () => { if (pendingRef.current.length) void flush() }
    const warn = (e: BeforeUnloadEvent) => { if (pendingRef.current.length) e.preventDefault() }
    window.addEventListener('online', retry)
    window.addEventListener('beforeunload', warn)
    return () => {
      if (current === flush) current = null
      window.removeEventListener('online', retry)
      window.removeEventListener('beforeunload', warn)
    }
  }, [flush])

  return { state, flush }
}
