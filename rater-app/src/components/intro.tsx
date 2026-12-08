import { Sheet } from '@/components/rich-text'
import { ToneDot } from '@/components/ruler'
import { Button } from '@/components/ui/button'
import { INTRO, RULES_A, RULES_B, SCALE_A, SCALE_B, type ScaleOption } from '@/lib/copy'

function Scale({ items }: { items: readonly ScaleOption[] }) {
  return (
    <dl className="border-rule divide-rule divide-y rounded-md border">
      {items.map((s) => (
        <div key={s.code} className="grid gap-1 px-4 py-3 sm:grid-cols-[13rem_1fr] sm:gap-4">
          <dt className="flex items-center gap-2 font-semibold"><ToneDot tone={s.tone} />{s.label}</dt>
          <dd className="text-ink">{s.hint}</dd>
        </div>
      ))}
    </dl>
  )
}

export function RulesA({ compact = false }: { compact?: boolean }) {
  return (
    <div className="max-w-[66ch] space-y-5 leading-relaxed">
      {!compact && <div className="space-y-3">{INTRO.map((p) => <p key={p}>{p}</p>)}</div>}
      <h2 className="text-bula pt-2 text-xl leading-tight font-bold text-balance">{RULES_A.title}</h2>
      <p>{RULES_A.lead}</p>
      <Scale items={SCALE_A} />
      <ul className="list-disc space-y-2 pl-5">
        {RULES_A.general.map((p) => <li key={p}>{p}</li>)}
      </ul>
      <h3 className="pt-1 text-lg leading-tight font-bold">Regras de leitura</h3>
      <ol className="list-decimal space-y-2 pl-5">
        {RULES_A.rules.map((p) => <li key={p}>{p}</li>)}
      </ol>
    </div>
  )
}

export function RulesB() {
  return (
    <div className="max-w-[66ch] space-y-5 leading-relaxed">
      <h2 className="text-bula text-xl leading-tight font-bold text-balance">{RULES_B.title}</h2>
      <p>{RULES_B.lead}</p>
      <Scale items={SCALE_B} />
      <ul className="list-disc space-y-2 pl-5">
        {RULES_B.general.map((p) => <li key={p}>{p}</li>)}
      </ul>
    </div>
  )
}

export function IntroScreen({ part, onNext }: { part: 'A' | 'B'; onNext: () => void }) {
  return (
    <Sheet className="mx-auto max-w-3xl space-y-6 p-5 pb-6 sm:p-10">
      <h1 className="text-2xl leading-tight font-bold text-balance sm:text-3xl">
        {part === 'A' ? 'Como avaliar' : 'Parte A concluída. Agora, a parte B'}
      </h1>
      {part === 'A' ? <RulesA /> : <RulesB />}
      <Button onClick={onNext} size="lg" className="h-12 w-full text-base sm:w-auto sm:px-8">
        {part === 'A' ? 'Começar a parte A' : 'Começar a parte B'}
      </Button>
    </Sheet>
  )
}
