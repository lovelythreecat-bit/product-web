import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

export const runtimePointer = resolve('.cache/browser/active-run')
export function runtimeDirectory() {
  return readFileSync(runtimePointer, 'utf8')
}
