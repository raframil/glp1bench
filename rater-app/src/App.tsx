import type { Session } from '@supabase/supabase-js'
import { BookOpen, ChevronLeft, ChevronRight, LogOut } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { IntroScreen, RulesA, RulesB } from '@/components/intro'
import { ItemAView } from '@/components/item-a'
import { ItemBView } from '@/components/item-b'
import { Login } from '@/components/login'
import { Profile } from '@/components/profile'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { Sheet } from '@/components/rich-text'
import {
  ITEMS_SHA, REVIEWED, SAMPLE_A, SAMPLE_B, SCREENS, screenLabel, screenUnits, type Screen,
} from '@/lib/items'
import { flushCurrent } from '@/lib/autosave'
import { loadLatest, type Rating } from '@/lib/ratings'
import { LOCAL, supabase } from '@/lib/supabase'

const POS_KEY = `d13-pos-${ITEMS_SHA.slice(0, 12)}`

function readPos(): number {
  try {
    const n = Number(localStorage.getItem(POS_KEY))
    return Number.isInteger(n) && n >= 0 && n < SCREENS.length ? n : 0
  } catch {
    return 0
  }
}

function Centered({ children }: { children: React.ReactNode }) {
  return <div className="flex min-h-svh items-center justify-center p-4">{children}</div>
}

export default function App() {
  const [session, setSession] = useState<Session | null | undefined>(undefined)
  const [profile, setProfile] = useState<boolean | undefined>(undefined)

  useEffect(() => {
    if (!supabase) return
    supabase.auth.getSession().then(({ data }) => setSession(data.session))
    const { data } = supabase.auth.onAuthStateChange((_e, s) => setSession(s))
    return () => data.subscription.unsubscribe()
  }, [])

  useEffect(() => {
    if (!supabase || !session) return
    supabase.from('rater_profiles').select('user_id').maybeSingle()
      .then(({ data }) => setProfile(!!data))
  }, [session])

  if (LOCAL) return <Rater email="modo local" />
  if (!supabase)
    return (
      <Centered>
        <Alert variant="destructive" className="max-w-md">
          <AlertTitle>Configuração ausente</AlertTitle>
          <AlertDescription>Defina VITE_SUPABASE_URL e VITE_SUPABASE_PUBLISHABLE_KEY.</AlertDescription>
        </Alert>
      </Centered>
    )
  if (session === undefined) return <Centered>Carregando…</Centered>
  if (!session) return <Login />
  if (profile === undefined) return <Centered>Carregando…</Centered>
  if (!profile) return <Profile onSaved={() => setProfile(true)} />
  return <Rater email={session.user.email ?? ''} />
}

function Rater({ email }: { email: string }) {
  const [pos, setPos] = useState(readPos)
  const [saved, setSaved] = useState<Record<string, Rating> | null>(null)
  const [error, setError] = useState('')
  const [showRules, setShowRules] = useState(false)
  const screen = SCREENS[pos]

  useEffect(() => {
    loadLatest().then(setSaved).catch(() => setError('Não foi possível carregar suas avaliações.'))
  }, [])

  /** Moves to screen n once the current screen's choices are saved; it stays put if they are
   * not, and the screen shows why. */
  const go = useCallback(async (n: number) => {
    if (!(await flushCurrent())) return
    const p = Math.max(0, Math.min(SCREENS.length - 1, n))
    setPos(p)
    setShowRules(false)
    try { localStorage.setItem(POS_KEY, String(p)) } catch { /* position is a convenience only */ }
    window.scrollTo({ top: 0 })
  }, [])

  const onStored = useCallback((rows: Rating[]) => {
    setSaved((s) => ({ ...s, ...Object.fromEntries(rows.map((r) => [r.unit_id, r])) }))
  }, [])

  async function signOut() {
    if (await flushCurrent()) await supabase?.auth.signOut()
  }

  const complete = (n: number) => {
    const units = screenUnits(SCREENS[n])
    return units.length > 0 && units.every((u) => saved?.[u])
  }

  if (!saved) return <Centered>{error || 'Carregando…'}</Centered>

  return (
    <div className="min-h-svh">
      <header className="bg-bula z-30 text-white lg:sticky lg:top-0">
        <div className="mx-auto flex max-w-7xl items-center gap-2 px-3 py-2.5 sm:px-4">
          <Button variant="ghost" size="icon" aria-label="Tela anterior" disabled={pos === 0}
            className="size-11 text-white hover:bg-white/15 hover:text-white disabled:opacity-40"
            onClick={() => go(pos - 1)}><ChevronLeft className="size-5" /></Button>
          <Select value={String(pos)} onValueChange={(v) => go(Number(v))}>
            <SelectTrigger aria-label="Ir para a tela"
              className="h-11 w-36 border-white/30 bg-white/10 text-base font-semibold text-white data-[size=default]:h-11 [&_svg]:text-white/80">
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="max-h-[60svh]">
              {SCREENS.map((s, n) => (
                <SelectItem key={n} value={String(n)} className="text-base">
                  {screenLabel(s)} {complete(n) ? '✓' : ''}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button variant="ghost" size="icon" aria-label="Próxima tela" disabled={pos === SCREENS.length - 1}
            className="size-11 text-white hover:bg-white/15 hover:text-white disabled:opacity-40"
            onClick={() => go(pos + 1)}><ChevronRight className="size-5" /></Button>
          <p className="ml-2 hidden text-white/85 md:block">{where(screen)}</p>
          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            {(screen.kind === 'A' || screen.kind === 'B') && (
              <Button variant="ghost" aria-expanded={showRules} onClick={() => setShowRules((v) => !v)}
                className="h-11 px-3 text-base text-white hover:bg-white/15 hover:text-white">
                <BookOpen className="size-5" /><span className="hidden sm:inline">Instruções</span>
              </Button>
            )}
            <Button variant="ghost" size="icon" aria-label={`Sair (${email})`} title={`Sair (${email})`}
              className="size-11 text-white hover:bg-white/15 hover:text-white"
              onClick={() => { void signOut() }}><LogOut className="size-5" /></Button>
          </div>
        </div>
        <ProgressStrip saved={saved} />
      </header>

      {(!REVIEWED || LOCAL) && (
        <div className="bg-v-partial/15 text-ink border-v-partial/40 border-b">
          <p className="mx-auto max-w-7xl px-4 py-2 text-sm text-pretty">
            {!REVIEWED && <><strong>Versão de teste:</strong> a tradução ainda não foi revisada. Não use para a avaliação real. </>}
            {LOCAL && <><strong>Modo local:</strong> nada é salvo fora desta aba.</>}
          </p>
        </div>
      )}

      <main className="mx-auto max-w-7xl space-y-4 px-3 py-4 sm:px-4 lg:py-6">
        {showRules && (
          <Sheet className="p-5 sm:p-8">{screen.kind === 'A' ? <RulesA compact /> : <RulesB />}</Sheet>
        )}
        <p className="text-muted-foreground text-sm md:hidden">{where(screen)}</p>
        {screen.kind === 'introA' && <IntroScreen part="A" onNext={() => go(pos + 1)} />}
        {screen.kind === 'introB' && <IntroScreen part="B" onNext={() => go(pos + 1)} />}
        {screen.kind === 'A' && (
          <ItemAView key={screen.item.id} item={screen.item} saved={saved} onStored={onStored}
            onNext={() => { void go(pos + 1) }} />
        )}
        {screen.kind === 'B' && (
          <ItemBView key={screen.item.id} item={screen.item} saved={saved} onStored={onStored}
            onNext={() => { void go(pos + 1) }} />
        )}
        {screen.kind === 'done' && <Done saved={saved} go={go} />}
      </main>
    </div>
  )
}

function where(s: Screen): string {
  if (s.kind === 'A') return `Parte A, tela ${SAMPLE_A.indexOf(s.item) + 1} de ${SAMPLE_A.length}`
  if (s.kind === 'B') return `Parte B, tela ${SAMPLE_B.indexOf(s.item) + 1} de ${SAMPLE_B.length}`
  return ''
}

/** Two-part progress in screens: Sample A items, then Sample B answers, filled as ratings are saved. */
function ProgressStrip({ saved }: { saved: Record<string, Rating> }) {
  const a = SAMPLE_A.map((x) => x.id)
  const b = SAMPLE_B.map((x) => x.claims.map((c) => c.claim_id))
  const doneA = a.filter((u) => saved[u]).length
  const doneB = b.filter((units) => units.every((u) => saved[u])).length
  return (
    <div className="mx-auto flex max-w-7xl items-center gap-3 px-3 pb-2.5 sm:px-4">
      <div className="flex h-2 flex-1 gap-1" aria-hidden>
        {[[doneA, a.length], [doneB, b.length]].map(([d, n], i) => (
          <div key={i} className="h-full overflow-hidden rounded-full bg-white/20" style={{ flexGrow: n }}>
            <div className="h-full rounded-full bg-white transition-[width]" style={{ width: `${(100 * d) / n}%` }} />
          </div>
        ))}
      </div>
      <p className="text-sm text-white/90 tabular-nums">
        <span className="sr-only">Avaliados: </span>A {doneA}/{a.length}, B {doneB}/{b.length}
      </p>
    </div>
  )
}

function Done({ saved, go }: { saved: Record<string, Rating>; go: (n: number) => void }) {
  const missing = SCREENS.map((s, n) => ({ s, n }))
    .filter(({ s }) => screenUnits(s).some((u) => !saved[u]))
  return (
    <Sheet className="mx-auto max-w-2xl space-y-4 p-6 sm:p-10">
      <h1 className="text-2xl leading-tight font-bold text-balance">
        {missing.length ? `Faltam ${missing.length} ${missing.length === 1 ? 'tela' : 'telas'}` : 'Avaliação concluída. Obrigado!'}
      </h1>
      {missing.length ? (
        <>
          <p>Estas telas ainda não têm avaliação salva. Toque numa delas para abrir.</p>
          <div className="flex flex-wrap gap-2">
            {missing.map(({ s, n }) => (
              <Button key={n} variant="outline" className="h-11 min-w-16 text-base" onClick={() => go(n)}>
                {screenLabel(s)}
              </Button>
            ))}
          </div>
        </>
      ) : (
        <p>Todas as avaliações foram salvas. Você pode fechar esta página.</p>
      )}
    </Sheet>
  )
}
