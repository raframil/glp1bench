import { APP_VERSION, ITEMS_SHA } from '@/lib/items'
import { LOCAL, supabase } from '@/lib/supabase'

export type Rating = {
  id?: number
  sample: 'A' | 'B'
  unit_id: string
  verdict: string
  translation_issue: boolean
  hard_to_judge: boolean
  comment: string
  seconds: number
  created_at?: string
}

const COLS = 'id, sample, unit_id, verdict, translation_issue, hard_to_judge, comment, seconds, created_at'
const memory: Rating[] = []

/** The rater's own ratings on this items file, last row per unit (rows are append-only). */
export async function loadLatest(): Promise<Record<string, Rating>> {
  if (LOCAL) return {}
  const { data, error } = await supabase!
    .from('ratings')
    .select(COLS)
    .eq('items_sha256', ITEMS_SHA)
    .order('id', { ascending: true })
  if (error) throw error
  const latest: Record<string, Rating> = {}
  for (const r of data as Rating[]) latest[r.unit_id] = r
  return latest
}

export async function appendRatings(rows: Rating[]): Promise<Rating[]> {
  if (LOCAL) {
    const stored = rows.map((r) => ({ ...r, id: memory.length + 1, created_at: new Date().toISOString() }))
    memory.push(...stored)
    return stored
  }
  const { data, error } = await supabase!
    .from('ratings')
    .insert(rows.map((r) => ({ ...r, items_sha256: ITEMS_SHA, app_version: APP_VERSION })))
    .select(COLS)
  if (error) throw error
  return data as Rating[]
}

export function same(a: Rating | undefined, b: Rating): boolean {
  return !!a && a.verdict === b.verdict && a.translation_issue === b.translation_issue
    && a.hard_to_judge === b.hard_to_judge && a.comment === b.comment
}
