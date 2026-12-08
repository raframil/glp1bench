import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined

export const supabase = url && key ? createClient(url, key) : null

/** `npm run dev` without credentials: a local preview that keeps ratings in memory only. */
export const LOCAL = !supabase && import.meta.env.DEV
