// telltale as a dsh plugin: it provides the paths the hooks bridge row in cordis.patch.yml reads, adds telltale's skills
// to dsh's catalog, and puts the `telltale` command on PATH for the shell the agent runs.
import { delimiter } from 'node:path'
import { fileURLToPath } from 'node:url'
import { provider } from './skills.js'

const PLUGIN = fileURLToPath(new URL('../plugin', import.meta.url))

export const name = 'telltale'

export function apply(ctx) {
  ctx.provide('telltale', { plugin: PLUGIN, hooks: fileURLToPath(new URL('./hooks.json', import.meta.url)) })
  ctx.plugin({ inject: ['skills'], apply: c => c.skills.registerProvider(() => provider(`${PLUGIN}/skills`)) })
  ctx.effect(() => {
    const before = process.env.PATH
    process.env.PATH = `${PLUGIN}/bin${delimiter}${before ?? ''}`
    return () => { process.env.PATH = before }
  })
}
