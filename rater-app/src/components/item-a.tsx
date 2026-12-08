import { useEffect, useState } from 'react'

import { Extras, ScreenEnd } from '@/components/decision'
import { PatientMessage, RichText, Sheet } from '@/components/rich-text'
import { Ruler } from '@/components/ruler'
import { ITEM_TYPE, SCALE_A, type Flags } from '@/lib/copy'
import type { ItemA } from '@/lib/items'
import { useAutosave } from '@/lib/autosave'
import type { Rating } from '@/lib/ratings'
import { cn } from '@/lib/utils'

type Props = {
  item: ItemA
  saved: Record<string, Rating>
  onStored: (rows: Rating[]) => void
  onNext: () => void
}

function ChecklistItem({ item, className }: { item: ItemA['item']; className?: string }) {
  const quotes = item.evidence_quotes ?? []
  return (
    <section className={cn('bg-bula-soft border-bula/25 rounded-lg border p-4 sm:p-5', className)}>
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="text-bula font-semibold">O que a resposta deveria transmitir</h2>
        <span className="text-bula/80 text-sm">{ITEM_TYPE[item.type] ?? item.type}</span>
      </div>
      <RichText text={item.text} className="read text-ink font-medium" />
      {quotes.length > 0 && (
        <div className="border-bula/20 mt-4 border-t pt-3">
          <h3 className="text-muted-foreground mb-1.5 text-sm font-semibold">O que a bula diz</h3>
          <ul className="space-y-2">
            {quotes.map((q) => (
              <li key={q} className="text-ink text-base leading-relaxed">“{q}”</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

export function ItemAView({ item, saved, onStored, onNext }: Props) {
  const mine = saved[item.id]
  const [verdict, setVerdict] = useState(mine?.verdict ?? '')
  const [flags, setFlags] = useState<Flags>({
    translation_issue: mine?.translation_issue ?? false, hard_to_judge: mine?.hard_to_judge ?? false,
  })
  const [comment, setComment] = useState(mine?.comment ?? '')
  const drafts = verdict
    ? [{ sample: 'A' as const, unit_id: item.id, verdict, ...flags, comment }] : []
  const { state, flush } = useAutosave(drafts, saved, onStored)

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target
      if (t instanceof HTMLTextAreaElement || t instanceof HTMLInputElement) return
      if (document.querySelector('[role=dialog]')) return
      const s = SCALE_A.find((x) => x.key === e.key)
      if (s) setVerdict(s.code)
      // A focused button already handles Enter itself.
      if (e.key === 'Enter' && !(t instanceof HTMLButtonElement)) onNext()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const label = 'A resposta cumpre o item?'
  return (
    <div className="grid gap-4 pb-8 lg:grid-cols-[minmax(0,1fr)_25rem] lg:gap-6">
      <ChecklistItem item={item.item} className="lg:hidden" />
      <Sheet className="space-y-7 p-5 sm:p-8">
        <PatientMessage date={item.date} message={item.message} />
        <section className="space-y-3">
          <h2 className="text-ink border-rule border-b pb-2 font-semibold">Resposta a avaliar</h2>
          <RichText text={item.answer} className="read" />
        </section>
      </Sheet>
      <aside className="space-y-4 lg:self-start">
        <ChecklistItem item={item.item} className="hidden lg:block" />
        <section className="bg-sheet border-rule space-y-3 rounded-lg border p-4">
          <h2 className="font-semibold">{label}</h2>
          <div className="hidden lg:block">
            <Ruler options={SCALE_A} value={verdict} onChange={setVerdict} layout="stack" showKeys label={label} />
          </div>
          <div className="lg:hidden">
            <Ruler options={SCALE_A} value={verdict} onChange={setVerdict} layout="grid" label={label} />
          </div>
        </section>
        <Extras id={item.id} flags={flags} setFlags={setFlags} comment={comment} setComment={setComment} />
        <ScreenEnd summary={verdict ? 'Item avaliado.' : 'Item ainda não avaliado.'} ready={!!verdict}
          state={state} retry={() => { void flush() }} onNext={onNext}
          empty="Escolha uma opção: ela é salva sozinha." />
      </aside>
    </div>
  )
}
