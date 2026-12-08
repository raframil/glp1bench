// Copy the D13 rater material into the app and record its SHA-256 (plan D13-R).
// Only the rater-facing JSON is copied; the unblinding key (key.json) never enters the app.
// Usage: npm run sync-items -- ../runs/exploratory/d13-adjudication-2026-10-14/ptbr/items_ptbr_reviewed.json
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { basename } from 'node:path'

const src = process.argv[2]
if (!src) throw new Error('usage: npm run sync-items -- <items json>')
if (basename(src).startsWith('key')) throw new Error('refusing to copy the unblinding key')
const bytes = readFileSync(src)
const data = JSON.parse(bytes.toString('utf8'))
for (const forbidden of ['arm', 'judge', 'stratum', 'primary_verdict', 'record_id'])
  if (bytes.includes(`"${forbidden}"`)) throw new Error(`field "${forbidden}" would unblind the rater`)
if (!Array.isArray(data.sample_a) || !Array.isArray(data.sample_b)) throw new Error('not a D13 items file')
const meta = {
  source: basename(src),
  sha256: createHash('sha256').update(bytes).digest('hex'),
  reviewed: data.meta?.released === true,
  sample_a: data.sample_a.length,
  sample_b: data.sample_b.length,
}
writeFileSync('src/data/items.json', bytes)
writeFileSync('src/data/items.meta.json', JSON.stringify(meta, null, 1) + '\n')
console.log(meta)
