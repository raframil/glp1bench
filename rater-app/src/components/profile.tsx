import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { supabase } from '@/lib/supabase'

function YesNo({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  return (
    <RadioGroup value={value} onValueChange={onChange} className="flex gap-6">
      {[['yes', 'Sim'], ['no', 'Não']].map(([v, l]) => (
        <div key={v} className="flex items-center gap-2">
          <RadioGroupItem value={v} id={`${id}-${v}`} />
          <Label htmlFor={`${id}-${v}`}>{l}</Label>
        </div>
      ))}
    </RadioGroup>
  )
}

/** The rater's background, recorded once (plan D13: profession and years of practice). */
export function Profile({ onSaved }: { onSaved: () => void }) {
  const [profession, setProfession] = useState('')
  const [years, setYears] = useState('')
  const [native, setNative] = useState('')
  const [wrote, setWrote] = useState('')
  const [error, setError] = useState('')
  const ready = profession.trim().length >= 2 && years !== '' && native && wrote

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    const { error } = await supabase!.from('rater_profiles').upsert({
      profession: profession.trim(),
      years_practice: Number(years),
      native_ptbr: native === 'yes',
      wrote_material: wrote === 'yes',
      updated_at: new Date().toISOString(),
    })
    if (error) setError('Não foi possível salvar. Tente de novo.')
    else onSaved()
  }

  return (
    <div className="flex min-h-svh items-start justify-center px-4 py-10 sm:items-center">
      <Card className="w-full max-w-lg">
        <CardHeader>
          <CardTitle className="text-bula text-2xl font-bold">Antes de começar</CardTitle>
          <CardDescription>
            Estas informações descrevem a avaliadora ou o avaliador no artigo, sem nome.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="profession">Profissão (por exemplo, enfermeira, farmacêutico)</Label>
              <Input id="profession" className="h-11 text-base" value={profession} onChange={(e) => setProfession(e.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="years">Anos de prática profissional</Label>
              <Input id="years" type="number" min={0} max={70} value={years}
                onChange={(e) => setYears(e.target.value)} className="h-11 w-32 text-base" />
            </div>
            <div className="space-y-2">
              <Label>O português do Brasil é a sua língua materna?</Label>
              <YesNo id="native" value={native} onChange={setNative} />
            </div>
            <div className="space-y-2">
              <Label>Você participou da escrita dos casos ou dos checklists deste estudo?</Label>
              <YesNo id="wrote" value={wrote} onChange={setWrote} />
            </div>
            {error && <p className="text-destructive text-sm">{error}</p>}
            <Button type="submit" disabled={!ready}>Continuar</Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
