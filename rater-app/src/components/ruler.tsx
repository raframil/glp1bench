import { useRef } from 'react'

import { cn } from '@/lib/utils'
import type { ScaleOption, Tone } from '@/lib/copy'

const TONE: Record<Tone, { bar: string; on: string; dot: string }> = {
  present: { bar: 'bg-v-present', on: 'bg-v-present border-v-present', dot: 'bg-v-present' },
  partial: { bar: 'bg-v-partial', on: 'bg-v-partial border-v-partial', dot: 'bg-v-partial' },
  absent: { bar: 'bg-v-absent', on: 'bg-v-absent border-v-absent', dot: 'bg-v-absent' },
  contradicted: {
    bar: 'bg-v-contradicted', on: 'bg-v-contradicted border-v-contradicted', dot: 'bg-v-contradicted',
  },
}

export function ToneDot({ tone, className }: { tone: Tone; className?: string }) {
  return <span aria-hidden className={cn('inline-block size-2.5 rounded-full', TONE[tone].dot, className)} />
}

type Props = {
  options: readonly ScaleOption[]
  value: string
  onChange: (v: string) => void
  label: string
  /** stack: one tall row per option with its hint; row: four segments side by side; grid: 2 x 2. */
  layout: 'stack' | 'row' | 'grid'
  showKeys?: boolean
}

/** The decision ruler: a radio group (one Tab stop, arrow keys move and choose). Each option
 * carries its verdict colour as a bar; the chosen one fills. */
export function Ruler({ options, value, onChange, label, layout, showKeys = false }: Props) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const current = Math.max(0, options.findIndex((o) => o.code === value))
  function onKeyDown(e: React.KeyboardEvent, i: number) {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
    if (!step) return
    e.preventDefault()
    const next = (i + step + options.length) % options.length
    onChange(options[next].code)
    refs.current[next]?.focus()
  }
  return (
    <div role="radiogroup" aria-label={label}
      className={cn(
        layout === 'stack' && 'grid gap-2',
        layout === 'row' && 'grid grid-cols-4 gap-1.5',
        layout === 'grid' && 'grid grid-cols-2 gap-2',
      )}>
      {options.map((o, i) => {
        const on = value === o.code
        return (
          <button key={o.code} type="button" role="radio" aria-checked={on}
            ref={(el) => { refs.current[i] = el }} tabIndex={i === current ? 0 : -1}
            onKeyDown={(e) => onKeyDown(e, i)} onClick={() => onChange(o.code)}
            className={cn(
              'group relative overflow-hidden rounded-md border text-left transition-colors',
              'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-bula',
              on ? cn(TONE[o.tone].on, 'text-white') : 'border-input bg-sheet hover:bg-muted',
              layout === 'stack' && 'py-3 pr-3 pl-5',
              layout === 'row' && 'flex min-h-12 flex-col items-center justify-center px-1 pt-2 pb-1.5 text-center lg:min-h-16 lg:px-3',
              layout === 'grid' && 'min-h-14 py-2 pr-2 pl-4 text-sm leading-snug',
            )}>
            <span aria-hidden className={cn(
              'absolute',
              layout === 'row' ? 'inset-x-0 top-0 h-1' : 'inset-y-0 left-0 w-1.5',
              on ? 'bg-white/35' : TONE[o.tone].bar,
            )} />
            {layout === 'row' ? (
              <>
                <span className="text-[0.8125rem] leading-tight font-semibold lg:text-base">
                  {o.label}
                  {showKeys && <span className={cn('ml-1.5 hidden text-xs font-normal lg:inline', on ? 'text-white/80' : 'text-muted-foreground')}>({o.key})</span>}
                </span>
                <span className={cn('mt-0.5 hidden text-xs leading-snug lg:block', on ? 'text-white/90' : 'text-muted-foreground')}>{o.hint}</span>
              </>
            ) : (
              <span className="block">
                <span className="font-semibold">{o.label}</span>
                {showKeys && (
                  <kbd className={cn('ml-2 rounded border px-1.5 text-xs font-normal',
                    on ? 'border-white/50 text-white/90' : 'text-muted-foreground')}>{o.key}</kbd>
                )}
                {layout === 'stack' && (
                  <span className={cn('mt-0.5 block text-sm leading-snug',
                    on ? 'text-white/90' : 'text-muted-foreground')}>{o.hint}</span>
                )}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
