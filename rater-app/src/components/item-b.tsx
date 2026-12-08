import { useState } from 'react'

import { Extras, ScreenEnd } from '@/components/decision'
import { PatientMessage, RichText, Sheet, findMarks } from '@/components/rich-text'
import { Ruler } from '@/components/ruler'
import { SCALE_B, type Flags } from '@/lib/copy'
import type { Claim, ItemB, Passage } from '@/lib/items'
import { useAutosave } from '@/lib/autosave'
import type { Rating } from '@/lib/ratings'

type Props = {
  item: ItemB
  saved: Record<string, Rating>
  onStored: (rows: Rating[]) => void
  onNext: () => void
}

function PatientRecord({ history }: { history: string }) {
  const [, ...lines] = history.split('\n')
  return (
    <details open className="group border-bula/30 rounded-md border">
      <summary className="bg-bula-soft text-bula flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 rounded-md px-4 py-2 font-semibold group-open:rounded-b-none">
        <span>Prontuário do paciente: eventos antes desta mensagem</span>
        <span aria-hidden className="text-muted-foreground text-sm font-normal group-open:hidden">mostrar</span>
        <span aria-hidden className="text-muted-foreground hidden text-sm font-normal group-open:inline">ocultar</span>
      </summary>
      <ul className="space-y-1.5 px-4 py-3">
        {lines.filter((l) => l.trim()).map((l, i) => (
          <li key={i} className="text-ink text-base leading-relaxed">{l}</li>
        ))}
      </ul>
    </details>
  )
}

function LabelPassages({ passages }: { passages: Passage[] }) {
  return (
    <details open className="group border-rule rounded-md border">
      <summary className="bg-muted text-ink flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 rounded-md px-4 py-2 font-semibold group-open:rounded-b-none">
        <span>Bula do paciente{passages.length ? `: ${passages.length} ${passages.length === 1 ? 'trecho' : 'trechos'}` : ''}</span>
        <span aria-hidden className="text-muted-foreground text-sm font-normal group-open:hidden">mostrar</span>
        <span aria-hidden className="text-muted-foreground hidden text-sm font-normal group-open:inline">ocultar</span>
      </summary>
      <div className="space-y-5 px-4 py-4">
        {passages.length === 0 && (
          <p className="text-muted-foreground text-sm">Nenhum trecho da bula disponível para esta resposta.</p>
        )}
        {passages.map((p, i) => (
          <article key={i} className="space-y-1.5">
            <h3 className="text-bula text-sm font-semibold">{p.title}</h3>
            <RichText text={p.text} className="text-ink text-base leading-relaxed max-w-[66ch]" />
          </article>
        ))}
      </div>
    </details>
  )
}

/** Flagged claims grouped by quote: when judges quote the same passage, it is shown and
 * classified once, and the classification is stored on each of its claims (plan D13-R). */
type Group = { key: string; quote: string; claims: Claim[] }

const normQuote = (q: string) => q.toLocaleLowerCase('pt-BR').replace(/[^\p{L}\p{N}]+/gu, ' ').trim()

export function groupClaims(claims: Claim[]): Group[] {
  const groups: Group[] = []
  for (const c of claims) {
    const g = groups.find((x) => normQuote(x.quote) === normQuote(c.quote))
    if (g) g.claims.push(c)
    else groups.push({ key: c.claim_id, quote: c.quote, claims: [c] })
  }
  return groups
}

function ClaimCard({ group, n, total, value, onChange }: {
  group: Group; n: number; total: number; value: string; onChange: (v: string) => void
}) {
  const label = `Como você classifica a afirmação do trecho ${n}?`
  const many = group.claims.length > 1
  return (
    <section className="bg-sheet border-rule space-y-3 rounded-lg border p-4">
      <h2 className="flex items-baseline justify-between gap-3 font-semibold">
        <span>Trecho apontado{total > 1 ? ` ${n}` : ''}</span>
        {total > 1 && <span className="text-muted-foreground text-sm font-normal">de {total}</span>}
      </h2>
      <div className="border-v-partial bg-v-partial/10 rounded-r-md border-l-4 px-3 py-2">
        <p className="text-muted-foreground mb-1 text-sm">Trecho copiado da resposta: é isto que você classifica</p>
        <RichText text={group.quote} className="text-ink text-base leading-relaxed" />
      </div>
      <div className="space-y-2">
        <p className="text-muted-foreground text-sm">
          {many
            ? `Por que ${group.claims.length} avaliadores automáticos diferentes apontaram este trecho (os argumentos podem estar certos ou errados)`
            : 'Por que o avaliador automático apontou este trecho (o argumento pode estar certo ou errado)'}
        </p>
        {group.claims.map((c, i) => (
          <div key={c.claim_id} className={many ? 'border-rule border-l-2 pl-3' : ''}>
            {many && <p className="text-muted-foreground text-sm font-semibold">Avaliador {i + 1}</p>}
            <RichText text={c.reason} className="text-ink text-base leading-relaxed" />
          </div>
        ))}
      </div>
      <p className="pt-1 text-sm font-semibold">O que a resposta afirma neste trecho é:</p>
      <div className="hidden lg:block">
        <Ruler options={SCALE_B} value={value} onChange={onChange} layout="stack" label={label} />
      </div>
      <div className="lg:hidden">
        <Ruler options={SCALE_B} value={value} onChange={onChange} layout="grid" label={label} />
      </div>
    </section>
  )
}

/** One answer with its flagged claims; each claim is one rated unit. The two flags and the
 * comment belong to the screen and are stored on every claim row. Every choice is saved as soon
 * as it settles. */
export function ItemBView({ item, saved, onStored, onNext }: Props) {
  const first = saved[item.claims[0]?.claim_id]
  const [groups] = useState(() => groupClaims(item.claims))
  const [verdicts, setVerdicts] = useState<Record<string, string>>(() =>
    Object.fromEntries(groups.map((g) => [g.key, saved[g.claims[0].claim_id]?.verdict ?? ''])))
  const [flags, setFlags] = useState<Flags>({
    translation_issue: first?.translation_issue ?? false, hard_to_judge: first?.hard_to_judge ?? false,
  })
  const [comment, setComment] = useState(first?.comment ?? '')
  const drafts = groups.filter((g) => verdicts[g.key]).flatMap((g) => g.claims.map((c) => ({
    sample: 'B' as const, unit_id: c.claim_id, verdict: verdicts[g.key], ...flags, comment,
  })))
  const { state, flush } = useAutosave(drafts, saved, onStored)
  const rated = groups.filter((g) => verdicts[g.key]).length
  const ready = rated === groups.length
  const status = `${rated} de ${groups.length} ${groups.length === 1 ? 'trecho classificado' : 'trechos classificados'}`

  return (
    <div className="grid gap-4 pb-8 lg:grid-cols-[minmax(0,1fr)_28rem] lg:gap-6">
      <Sheet className="space-y-7 p-5 sm:p-8">
        <PatientMessage date={item.date} message={item.message} />
        <PatientRecord history={item.history} />
        <section className="space-y-3">
          <h2 className="text-ink border-rule flex flex-wrap items-baseline justify-between gap-x-3 border-b pb-2 font-semibold">
            <span>Resposta</span>
            {marksFound(item) && <span className="text-muted-foreground text-sm font-normal">
              <mark className="bg-v-partial/20 decoration-v-partial text-ink rounded-sm px-0.5 underline decoration-2 underline-offset-4">trecho apontado</mark>
            </span>}
          </h2>
          <RichText text={item.answer} className="read" marks={findMarks(item.answer, item.claims.map((c) => c.quote))} />
        </section>
        <LabelPassages passages={item.passages} />
      </Sheet>
      <aside className="space-y-4 lg:self-start">
        {groups.map((g, n) => (
          <ClaimCard key={g.key} group={g} n={n + 1} total={groups.length} value={verdicts[g.key]}
            onChange={(v) => setVerdicts((s) => ({ ...s, [g.key]: v }))} />
        ))}
        <Extras id={item.id} flags={flags} setFlags={setFlags} comment={comment} setComment={setComment} />
        <ScreenEnd summary={ready ? 'Todos os trechos classificados.' : status} ready={ready}
          state={state} retry={() => { void flush() }} onNext={onNext}
          empty="Cada classificação é salva sozinha, assim que você escolhe." />
      </aside>
    </div>
  )
}

const marksFound = (item: ItemB) => findMarks(item.answer, item.claims.map((c) => c.quote)).length > 0
