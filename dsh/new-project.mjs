/** Offline project initializer. Never loaded by the DSH runtime. */
import { createHash } from 'node:crypto'
import {
  existsSync, lstatSync, mkdirSync, readFileSync, realpathSync, writeFileSync,
} from 'node:fs'
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const script = fileURLToPath(import.meta.url)
const here = dirname(script)
const bundled = existsSync(join(here, 'resources'))
const distribution = bundled ? here : dirname(here)
const root = bundled ? join(here, 'resources') : distribution
const required = [
  'qx.py', 'LICENSE', 'knowledge/INDEX.md', 'knowledge/MACHINE-INDEX.json',
  'knowledge/CONFLICTS.md', 'knowledge/index.py', 'workflow/README.md',
  'tools/qx.py', 'tools/README.md', 'catalog/actions.json', 'catalog/nodes.json',
  'catalog/README.md', 'tools/UI.md', 'tools/REFERENCE.md', 'tools/reference.py',
  'tools/PROTOTYPES.md', 'tools/EXTRA.md',
  'catalog/chapters.json', 'catalog/entries.json', 'catalog/intents.json', 'catalog/enums.json',
]
const pluginFiles = [
  'package.json', 'index.js', 'cordis.patch.yml', 'check.mjs', 'new-project.mjs',
  'README.md', 'icon.svg', 'locale/zh.json', 'locale/en.json',
]
const reserved = /^(?:CON|PRN|AUX|NUL|CLOCK\$|COM\d|LPT\d)(?:\.|$)/i
const inTree = (parent, path) => {
  const rel = relative(parent, path)
  return !isAbsolute(rel) && rel.split(sep)[0] !== '..'
}

function requireState(ok) {
  if (!ok) throw new Error('Invalid project layout or checksum')
}

function load(base, name) {
  let path = base
  requireState(!lstatSync(path).isSymbolicLink())
  for (const part of name.split('/')) {
    path = join(path, part)
    requireState(!lstatSync(path).isSymbolicLink())
  }
  const stat = lstatSync(path)
  requireState(stat.isFile() && stat.size < 16 * 1024 * 1024 &&
    inTree(realpathSync(base), realpathSync(path)))
  return readFileSync(path)
}

export function reviewedFiles() {
  requireState(bundled || basename(here) === 'dsh')
  const metadata = JSON.parse(load(here, 'package.json'))
  const manifest = JSON.parse(load(root, 'packaging/files.json'))
  requireState(metadata.name === 'dsh-miliastra' && manifest.version === metadata.version)
  const data = new Map()
  const names = new Set()
  const digest = bytes => createHash('sha256').update(bytes).digest('hex')
  for (const name of pluginFiles) {
    requireState(digest(load(here, name)) === manifest.files['dsh/' + name])
  }
  for (const [name, expected] of Object.entries(manifest.files)) {
    if (!/^(?:knowledge|catalog|workflow|tools)\//.test(name) &&
        name !== 'qx.py' && name !== 'LICENSE') continue
    requireState(name === 'LICENSE' || name === 'qx.py' ||
      /^(?:knowledge|catalog|workflow|tools)\/(?:[\w-]+\/)*[\w-]+\.(?:md|py|json)$/.test(name))
    const parts = name.split('/')
    requireState(parts.every(part => !reserved.test(part) &&
      !['node_modules', 'workspace', '__pycache__'].includes(part.toLowerCase())))
    requireState(!names.has(name.toLowerCase()))
    names.add(name.toLowerCase())
    const bytes = load(name === 'LICENSE' ? distribution : root, name)
    requireState(digest(bytes) === expected)
    data.set(name, bytes)
  }
  requireState(required.every(name => data.has(name)))
  return data
}

function initialize(target) {
  const dir = resolve(target)
  const parent = dirname(dir)
  const leaf = basename(dir)
  requireState(!existsSync(dir) && /^[\p{L}\p{N}_ -][\p{L}\p{N}_. -]*$/u.test(leaf) &&
    leaf.trim() === leaf && !leaf.endsWith('.') && !reserved.test(leaf))
  requireState(!dir.split(sep).some(part => ['.dsh', 'node_modules'].includes(part.toLowerCase())))
  requireState(!lstatSync(parent).isSymbolicLink() && lstatSync(parent).isDirectory())
  requireState(!inTree(realpathSync(distribution), realpathSync(parent)))
  const files = reviewedFiles()
  mkdirSync(dir, {mode: 0o700})
  const canonical = realpathSync(dir)
  const makeDir = path => {
    if (!existsSync(path)) mkdirSync(path, {mode: 0o700})
    requireState(!lstatSync(path).isSymbolicLink() && lstatSync(path).isDirectory() &&
      inTree(canonical, realpathSync(path)))
  }
  makeDir(join(dir, 'workspace'))
  for (const [name, bytes] of files) {
    const parts = name.split('/')
    const file = parts.pop()
    let current = dir
    for (const part of parts) {
      current = join(current, part)
      makeDir(current)
    }
    writeFileSync(join(current, file), bytes, {flag:'wx', mode:0o600})
  }
  return files.size
}

if (process.argv[1] && resolve(process.argv[1]) === script) {
  if (process.argv.length !== 3 || !process.argv[2].trim()) {
    console.error('请指定一个新项目目录，例如 node new-project.mjs ../MyLevel')
    process.exitCode = 2
  } else {
    try {
      const count = initialize(process.argv[2])
      console.log(JSON.stringify({ok:true, files:count, workspace:'workspace/'}))
    } catch {
      console.error('创建失败。请核对发行包摘要，使用包外已有父目录下的全新目录名。不会覆盖已有文件。')
      process.exitCode = 1
    }
  }
}
