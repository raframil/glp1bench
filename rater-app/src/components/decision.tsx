import { AlertCircle, Check, Loader2, MessageSquare, MessageSquarePlus } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import type { SaveState } from '@/lib/autosave'
import { FLAGS, type Flags } from '@/lib/copy'
import { cn } from '@/lib/utils'

/** The two optional flags (plan D13-R) as labelled checkboxes, and the optional comment. */
export function Extras({ id, flags, setFlags, comment, setComment }: {
  id: string
  flags: Flags
  setFlags: (f: Flags) => void
  comment: string
  setComment: (v: string) => void
}) {
  return (
    <div className="space-y-3">
      <fieldset className="space-y-2">
        <legend className="text-muted-foreground mb-2 text-sm font-semibold">Marcas opcionais</legend>
        {(Object.keys(FLAGS) as (keyof Flags)[]).map((k) => (
          <Label key={k} htmlFor={`${id}-${k}`}
            className="has-data-[state=checked]:border-v-partial has-data-[state=checked]:bg-v-partial/10 bg-sheet flex min-h-11 cursor-pointer items-start gap-3 rounded-md border px-3 py-2.5 font-normal">
            <Checkbox id={`${id}-${k}`} className="mt-0.5" checked={flags[k]}
              onCheckedChange={(v) => setFlags({ ...flags, [k]: v === true })} />
            <span className="leading-snug">
              <span className="block">{FLAGS[k].label}</span>
              <span className="text-muted-foreground block text-sm">{FLAGS[k].hint}</span>
            </span>
          </Label>
        ))}
      </fieldset>
      <CommentButton comment={comment} setComment={setComment} />
    </div>
  )
}

const CHIP = 'inline-flex h-9 items-center gap-1.5 rounded-full border px-2.5 text-[0.8125rem] transition-colors sm:px-3 sm:text-sm'

/** The optional comment, written in a dialog. Closing the dialog in any way keeps what was
 * written; the comment is then saved with the screen. */
export function CommentButton({ comment, setComment, className }: {
  comment: string
  setComment: (v: string) => void
  className?: string
}) {
  const [draft, setDraft] = useState(comment)
  const [open, setOpen] = useState(false)
  const label = comment ? 'Comentário escrito' : 'Comentário'
  function openChange(o: boolean) {
    if (o) setDraft(comment)
    else setComment(draft.trim())
    setOpen(o)
  }
  return (
    <Dialog open={open} onOpenChange={openChange}>
      <DialogTrigger asChild>
        <button type="button" aria-label={label} title={label} className={cn(
          CHIP,
          comment ? 'border-bula bg-bula-soft text-bula font-semibold'
            : 'bg-sheet text-muted-foreground border-input hover:bg-muted', className)}>
          {comment ? <MessageSquare className="size-4" /> : <MessageSquarePlus className="size-4" />}
          {label}
        </button>
      </DialogTrigger>
      <DialogContent className="bg-sheet">
        <DialogHeader>
          <DialogTitle>Comentário (opcional)</DialogTitle>
          <DialogDescription>
            Explique uma dúvida, um trecho confuso ou o motivo da sua escolha. O comentário é salvo
            automaticamente com esta tela quando você fecha esta janela.
          </DialogDescription>
        </DialogHeader>
        <Textarea value={draft} rows={5} className="text-base" autoFocus
          onChange={(e) => setDraft(e.target.value)} />
        <DialogFooter className="gap-2">
          {comment && (
            <Button variant="outline" className="h-11"
              onClick={() => { setDraft(''); setComment(''); setOpen(false) }}>Apagar comentário</Button>
          )}
          <Button className="h-11" onClick={() => openChange(false)}>Concluir</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** Where the screen's choices stand, next to the action that changes them. */
export function SaveStatus({ state, retry, empty, className }: {
  state: SaveState
  retry: () => void
  empty: string
  className?: string
}) {
  const time = (at?: string) => at
    ? new Date(at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) : ''
  if (state.kind === 'error')
    return (
      <div role="alert" className={cn('text-v-contradicted flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-semibold', className)}>
        <span className="flex items-center gap-1.5"><AlertCircle className="size-4 shrink-0" />
          Não foi possível salvar. Verifique a conexão.</span>
        <button type="button" onClick={retry}
          className="text-bula min-h-9 underline underline-offset-4">Tentar de novo</button>
      </div>
    )
  return (
    <p role="status" className={cn('text-muted-foreground flex items-center gap-1.5 text-sm', className)}>
      {state.kind === 'saving' && <><Loader2 className="size-4 shrink-0 animate-spin motion-reduce:animate-none" /> Salvando…</>}
      {state.kind === 'saved' && <><Check className="text-v-present size-4 shrink-0" />
        <span><span className="text-v-present font-semibold">Salvo</span> às {time(state.at)}</span></>}
      {state.kind === 'idle' && empty}
    </p>
  )
}

/** The closing block of every rating screen: progress, save state and the way on. */
export function ScreenEnd({ summary, ready, state, retry, empty, onNext }: {
  summary: string
  ready: boolean
  state: SaveState
  retry: () => void
  empty: string
  onNext: () => void
}) {
  return (
    <div className="bg-sheet border-rule space-y-3 rounded-lg border p-4">
      <p className="text-sm font-semibold">{summary}</p>
      <SaveStatus state={state} retry={retry} empty={empty} />
      <Button onClick={onNext} variant={ready ? 'default' : 'outline'} size="lg"
        className={cn('h-12 w-full text-base', !ready && 'bg-sheet')}>
        {ready ? 'Próxima tela' : 'Pular por enquanto'}
      </Button>
    </div>
  )
}
