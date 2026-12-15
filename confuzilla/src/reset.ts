import { copyFileSync, mkdirSync } from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const seed = fileURLToPath(new URL('../data/seed.json', import.meta.url))
const state = process.env.CONFUZILLA_DATA_FILE
  ? process.env.CONFUZILLA_DATA_FILE
  : fileURLToPath(new URL('../data/state.json', import.meta.url))
mkdirSync(dirname(state), { recursive: true })
copyFileSync(seed, state)
console.log('Przywrócono dane startowe Confuzilli:', state)
