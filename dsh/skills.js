// telltale's skills for dsh, read from plugin/skills: the same files Claude Code loads, adapted where the two differ.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

// Claude Code namespaces a plugin's skills (/telltale:run); dsh does not, so the generic names get a prefix.
const RENAMED = { run: 'telltale-run', settle: 'telltale-settle', status: 'telltale-status' }
const BUNDLED_SKILL_RANK = 600 // dsh-skill's rank for packaged skills

function parse(text) {
  const m = /^---\n([\s\S]*?)\n---\n?/.exec(text)
  const meta = {}
  for (const line of (m ? m[1] : '').split('\n')) {
    const at = line.indexOf(':')
    if (at > 0) meta[line.slice(0, at).trim()] = line.slice(at + 1).trim().replace(/^"(.*)"$/, '$1')
  }
  return { meta, body: m ? text.slice(m[0].length) : text }
}

// Claude Code fills $ARGUMENTS; dsh leaves the user's words after the command in their message, so the body names the
// placeholders the user filled. Commands are typed as dsh names them.
function adapt(text, hint) {
  return text
    .replaceAll('$ARGUMENTS', hint || 'what the user wrote after the command')
    .replace(/\/telltale:([a-z-]+)/g, (_, n) => `/${RENAMED[n] ?? n}`)
}

/** The skills under `dir`, each as dsh's registry takes it. */
export function skills(dir) {
  return readdirSync(dir, { withFileTypes: true }).filter(e => e.isDirectory()).map(e => {
    const { meta, body } = parse(readFileSync(join(dir, e.name, 'SKILL.md'), 'utf8'))
    const hint = meta['argument-hint']
    return {
      name: RENAMED[meta.name] ?? meta.name,
      description: adapt(meta.description, hint),
      invocation: { modelInvocable: meta['disable-model-invocation'] !== 'true', userInvocable: meta['user-invocable'] !== 'false' },
      provider: 'telltale',
      source: 'bundled',
      resourceBase: { kind: 'directory', path: join(dir, e.name) },
      content: adapt(body, hint),
    }
  })
}

/** A dsh skill provider over the skills under `dir`; a skill's body is read again each time it is loaded. */
export function provider(dir) {
  return {
    name: 'telltale',
    list: () => Promise.resolve(skills(dir).map(({ content, ...s }) => ({ ...s, rank: BUNDLED_SKILL_RANK, locator: s.name }))),
    get: candidate => Promise.resolve(skills(dir).find(s => s.name === candidate.locator)),
  }
}
