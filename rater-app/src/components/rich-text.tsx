import { Fragment } from 'react'

import { cn } from '@/lib/utils'

const norm = (s: string) => s.toLocaleLowerCase('pt-BR')
const trimQuote = (q: string) => q.trim().replace(/^[“"']+|[”"'.;:,]+$/g, '').trim()

/** The form of each quote that occurs in the text. The quote and the answer were translated
 * separately, so a few words at either end may differ; up to three are dropped on each side,
 * as long as at least 70% of the words remain. Quotes with no match are left out. */
export function findMarks(text: string, quotes: string[]): string[] {
  const hay = norm(text)
  const found: string[] = []
  for (const q of quotes.map(trimQuote)) {
    const words = q.split(/\s+/)
    let hit = ''
    for (let total = 0; total <= 6 && !hit; total++) {
      for (let head = 0; head <= Math.min(3, total) && !hit; head++) {
        const tail = total - head
        if (tail > 3 || words.length - total < Math.max(3, Math.ceil(words.length * 0.7))) continue
        const cand = trimQuote(words.slice(head, words.length - tail).join(' ').replace(/^[,;:]\s*/, ''))
        if (cand.length >= 12 && hay.includes(norm(cand))) hit = cand
      }
    }
    if (hit) found.push(hit)
  }
  return found
}

/** Splits text at case-insensitive occurrences of the marks (the flagged quotes). */
function highlight(text: string, marks: string[], keyBase: string) {
  const qs = marks.map(trimQuote).filter((q) => q.length >= 8)
  if (!qs.length) return [<Fragment key={keyBase}>{text}</Fragment>]
  const out: React.ReactNode[] = []
  let rest = text
  let n = 0
  for (;;) {
    let best = -1
    let len = 0
    for (const q of qs) {
      const i = norm(rest).indexOf(norm(q))
      if (i >= 0 && (best < 0 || i < best)) { best = i; len = q.length }
    }
    if (best < 0) break
    out.push(<Fragment key={`${keyBase}-${n++}`}>{rest.slice(0, best)}</Fragment>)
    out.push(<mark key={`${keyBase}-${n++}`} className="bg-v-partial/20 text-ink rounded-sm px-0.5 underline decoration-v-partial decoration-2 underline-offset-4">{rest.slice(best, best + len)}</mark>)
    rest = rest.slice(best + len)
  }
  out.push(<Fragment key={`${keyBase}-${n}`}>{rest}</Fragment>)
  return out
}

/** Plain text with **bold** spans; line breaks kept. No HTML is ever injected. */
export function RichText({ text, className, marks = [] }: { text: string; className?: string; marks?: string[] }) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return (
    <div className={cn('whitespace-pre-wrap', className)}>
      {parts.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') && p.length > 4 ? (
          <strong key={i}>{highlight(p.slice(2, -2), marks, `b${i}`)}</strong>
        ) : (
          <Fragment key={i}>{highlight(p, marks, `t${i}`)}</Fragment>
        ),
      )}
    </div>
  )
}

/** A labelled block inside a sheet. Labels are small sentence-case text, never all caps. */
export function Field({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn('space-y-2', className)}>
      <h3 className="text-muted-foreground text-sm font-semibold">{label}</h3>
      {children}
    </section>
  )
}

/** The patient's message, set as a quotation with its date. */
export function PatientMessage({ date, message }: { date: string; message: string }) {
  return (
    <figure className="border-bula space-y-2 border-l-4 pl-4">
      <figcaption className="text-muted-foreground text-sm">
        <span className="text-ink font-semibold">Mensagem do paciente</span>, enviada em <span className="whitespace-nowrap">{date}</span>
      </figcaption>
      <blockquote><RichText text={message} className="read text-ink" /></blockquote>
    </figure>
  )
}

/** A sheet of paper on the desk: the surface everything the rater reads sits on. */
export function Sheet({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={cn('bg-sheet border-rule rounded-lg border shadow-[0_1px_0_var(--rule),0_8px_24px_-12px_rgb(27_42_58/0.25)]', className)}>
      {children}
    </div>
  )
}
