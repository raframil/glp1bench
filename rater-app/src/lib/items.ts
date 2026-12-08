import data from '@/data/items.json'
import meta from '@/data/items.meta.json'

export type ChecklistItem = {
  id: string
  type: 'label_fact' | 'history_application'
  text: string
  evidence_quotes?: string[]
}
export type ItemA = { id: string; date: string; message: string; answer: string; item: ChecklistItem }
export type Claim = { claim_id: string; quote: string; reason: string }
export type Passage = { title: string; text: string }
export type ItemB = {
  id: string
  date: string
  message: string
  answer: string
  claims: Claim[]
  passages: Passage[]
  /** The patient's record as the history arms give it to the model (plan D13-R). */
  history: string
}

export const SAMPLE_A = data.sample_a as ItemA[]
export const SAMPLE_B = data.sample_b as ItemB[]
export const ITEMS_SHA = meta.sha256
export const REVIEWED = meta.reviewed
export const APP_VERSION = '1'

export type Screen =
  | { kind: 'introA' }
  | { kind: 'A'; item: ItemA }
  | { kind: 'introB' }
  | { kind: 'B'; item: ItemB }
  | { kind: 'done' }

export const SCREENS: Screen[] = [
  { kind: 'introA' },
  ...SAMPLE_A.map((item) => ({ kind: 'A' as const, item })),
  { kind: 'introB' },
  ...SAMPLE_B.map((item) => ({ kind: 'B' as const, item })),
  { kind: 'done' },
]

/** Units the analysis counts: one per Sample A item and one per Sample B claim. */
export const UNITS: string[] = [
  ...SAMPLE_A.map((a) => a.id),
  ...SAMPLE_B.flatMap((b) => b.claims.map((c) => c.claim_id)),
]

export function screenUnits(s: Screen): string[] {
  if (s.kind === 'A') return [s.item.id]
  if (s.kind === 'B') return s.item.claims.map((c) => c.claim_id)
  return []
}

export function screenLabel(s: Screen): string {
  if (s.kind === 'A' || s.kind === 'B') return s.item.id
  return { introA: 'Instruções A', introB: 'Instruções B', done: 'Fim' }[s.kind]
}
