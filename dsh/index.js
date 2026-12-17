/**
 * Read-only DSH tools. The preset also includes DSH's own workspace tools.
 * This runtime module starts no subprocesses and reads only packaged resources.
 */
import { existsSync, lstatSync, readFileSync, realpathSync } from 'node:fs'
import { basename, dirname, isAbsolute, join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'miliastra'
export const inject = ['tools']

const here = dirname(fileURLToPath(import.meta.url))
const bundled = join(here, 'resources')
const sourceTree = basename(here) === 'dsh' && existsSync(join(dirname(here), 'qx.py'))
const root = !existsSync(bundled) && sourceTree ? dirname(here) : bundled
const graphKinds = [20000, 20001, 20002, 20007]
const handbooks = new Set([
  'knowledge/INDEX.md', 'knowledge/CONFLICTS.md', 'workflow/README.md', 'tools/README.md',
  'catalog/README.md', 'tools/UI.md', 'tools/REFERENCE.md',
  'tools/PROTOTYPES.md', 'tools/EXTRA.md',
  'workflow/making.md', 'workflow/verification.md', 'workflow/recovery.md',
  'workflow/collaboration.md', 'workflow/templates/brief.md',
  'workflow/templates/change.md', 'workflow/templates/review.md',
])
const maxPage = 3600

function readResource(path) {
  // Only internal catalog names and checked, indexed handbook paths reach this point.
  if (typeof path !== 'string' || !/^[A-Za-z0-9_/-]+\.(?:md|json)$/.test(path)) {
    throw new Error('Invalid resource name')
  }
  if (lstatSync(root).isSymbolicLink()) throw new Error('Use an unpacked resource directory')
  let current = root
  for (const segment of path.split('/')) {
    if (!segment) throw new Error('Missing resource name')
    current = join(current, segment)
    if (lstatSync(current).isSymbolicLink()) throw new Error('Linked resource refused')
  }
  const inside = relative(realpathSync(root), realpathSync(current))
  const stat = lstatSync(current)
  if (!inside || isAbsolute(inside) || inside.split(sep)[0] === '..' ||
      !stat.isFile() || stat.size > 16 * 1024 * 1024) throw new Error('Unexpected resource')
  return readFileSync(current, 'utf8').replace(/^\uFEFF/, '')
}

const normalize = s => String(s).normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')
const brief = (s, length = 144) => String(s || '').slice(0, length)

function pairs(text) {
  const words = new Set()
  for (let i = 1; i < text.length; i++) words.add(text.slice(i - 1, i + 1))
  return words
}

function loadIndex() {
  const json = path => JSON.parse(readResource(path))
  const entries = json('knowledge/MACHINE-INDEX.json').entries
  const docs = new Map()
  const safe = new Set(handbooks)
  for (const e of entries) {
    if (!/^entries\/[a-zA-Z0-9_-]+\.md$/.test(e.path) || docs.has(e.id)) {
      throw new Error('Invalid guide index')
    }
    const file = 'knowledge/' + e.path
    safe.add(file)
    docs.set(e.id, file)
  }
  const data = {docs, safe, entries, boundaries:json('catalog/entries.json')}
  for (const name of ['nodes', 'actions', 'chapters', 'enums', 'intents']) {
    data[name] = json('catalog/' + name + '.json')
  }
  return data
}

// Match the portable qx.py ranking, so a user can repeat a lookup without DSH.
function find(data, args) {
  const q = normalize(args.query), grams = pairs(q)
  const limit = args.limit ?? 3
  if (!q || args.query.length > 360 || limit < 1 || limit > 6 ||
      (args.graphKind !== undefined && !graphKinds.includes(args.graphKind))) {
    return {ok:false, reason:'请输入简短玩法或故障描述。limit 范围为 1 到 6，请核对图种。'}
  }
  const raw = args.query.trim().toLowerCase()
  const direct = (...options) => options.some(v => raw === String(v).toLowerCase()) ? 1000 : 0
  const score = field => {
    const value = normalize(field || '')
    if (!value) return 0
    if (q === value) return 90
    if (value.length > 1 && q.includes(value)) return 17 + 3 * Math.min(18, value.length)
    if (value.includes(q)) return 12 + 2 * Math.min(18, q.length)
    let hits = 0
    for (const pair of grams) if (value.includes(pair) && ++hits === 8) break
    return hits * 2
  }
  const best = (rows, weight) => {
    const ranked = rows.map(row => ({row, score:weight(row)})).filter(r => r.score > 0)
    ranked.sort((a,b) => b.score - a.score)
    const found = [], seen = new Set()
    for (const {row} of ranked) {
      if (row.action && seen.has(row.action)) continue
      if (row.action) seen.add(row.action)
      found.push(row)
      if (found.length === limit) break
    }
    return found
  }

  const actions = new Map(), defs = new Map(), topics = new Map()
  for (const intent of data.intents) {
    const matches = intent.terms.map(normalize).filter(term => term && q.includes(term))
    if (!matches.length) continue
    const weight = 34 + Math.max(...matches.map(t => t.length)) * 6 + Math.min(matches.length, 4) * 3
    const link = (table, names, factor = 1) => names.forEach((name, i) =>
      table.set(name, Math.max(table.get(name) || 0, weight * factor * 6 / (6 + i))))
    link(actions, intent.actions)
    link(defs, intent.nodes)
    link(topics, intent.entries || [], 1.4)
  }
  const actionWeight = key => actions.get(key) || 0
  const guides = best(data.entries, e => {
    const title = score(e.title)
    const keywords = [...e.keywords, ...e.questions, ...e.actions, ...e.nodes]
    const related = Math.max(0, ...e.actions.map(actionWeight),
      ...e.nodes.map(key => defs.get(Number(key.split(':')[0])) || 0))
    return direct(e.id, e.title) + (topics.get(e.id) || 0) + Math.max(title, ...keywords.map(score)) +
      0.3 * (title + score(e.summary)) + 0.45 * related
  })
  const nodes = rows => best(rows.filter(n => args.graphKind === undefined || args.graphKind === n.graphKind),
    n => direct(n.name, n.key, n.definitionId) + Math.max(score(n.name), score(n.family) * 0.25) +
      (defs.get(n.definitionId) || 0))
  const ops = best(data.actions, a => direct(a.key, a.action, a.title) +
    Math.max(score(a.action), score(a.title), score(a.purpose)) + actionWeight(a.action))
  const chapters = best(data.chapters, c => direct(c.key, c.title) + score(c.title) +
    0.5 * Math.max(0, ...c.actions.map(actionWeight)))
  const enums = best(data.enums, e => direct('enum:' + e.id, e.name) + score(e.name) +
    0.5 * Math.max(0, ...e.options.map(opt => score(opt.name))))
  return {
    ok:true,
    entries:guides.map(e => ({id:e.id, title:e.title, path:data.docs.get(e.id), summary:brief(e.summary)})),
    nodes:nodes(data.nodes).map(n => ({key:n.key, name:n.name, editorBinding:Boolean(n.editorBinding)})),
    boundaries:nodes(data.boundaries).map(n => ({key:n.key, name:n.name})),
    actions:ops.map(a => ({key:a.key, action:a.action, title:a.title, entrypoint:a.entrypoint,
      baseRequired:a.baseRequired, sdkCall:a.sdkCall, sdkExport:a.sdkExport})),
    chapters:chapters.map(c => ({key:c.key, title:c.title})),
    enums:enums.map(e => ({key:'enum:' + e.id, name:e.name})),
    note:'命中只代表候选。按图种、端口和适用条件复查，未命中时改用物件名、动作或症状。'
  }
}

// Show the request contract separately from catalog data. No tool here executes it.
export function actionRoute(row) {
  const requiredParams = row.schema.required || []
  const guides = ['catalog/README.md']
  const common = {entrypoint:row.entrypoint, requiredParams, guides}
  if (row.entrypoint === 'reference') {
    guides.push('tools/REFERENCE.md')
    const fields = ['key', 'params']
    if (row.artifact === 'reference' || row.action === 'world.center') fields.push('catalog')
    if (row.baseRequired) fields.push('base')
    return {...common, script:'tools/reference.py', key:row.action, fields,
      note:'只读查询。不要传 op 或 out。catalog 指用户提供的工作区资料，base 指工作区关卡副本。'}
  }
  if (row.entrypoint === 'export' && row.sdkExport) {
    guides.push('tools/UI.md')
    return {...common, script:'tools/qx.py', op:'export', action:row.action,
      fields:['op', 'action', 'params'], saveFields:['out'], suffix:row.artifact === 'csv' ? '.csv' : '.lua',
      note:'先预览文本。无需关卡副本，保存时指定全新文本文件。生成后不执行、不安装。'}
  }
  if (row.entrypoint === 'call' && row.sdkCall) {
    guides.push('tools/README.md')
    if (row.action.startsWith('ui.')) guides.push('tools/UI.md')
    if (requiredParams.some(k => ['source','sourceId','prototype','sources'].includes(k))) {
      guides.push('tools/PROTOTYPES.md')
    }
    guides.push('tools/EXTRA.md')
    return {...common, script:'tools/qx.py', op:'call', key:row.action,
      fields:['op', 'key', 'params', 'base'], saveFields:['baseSha256','out'],
      note:'用 list 和 describe 复核。先 inspect 副本，省略 out 预演。写出只用全新路径。'}
  }
  return {...common, entrypoint:'manual', script:null, fields:[],
    note:'仅提供编辑器操作依据与参数说明。不要为此动作构造执行请求。'}
}

function page(text, args) {
  const start = args.offset ?? 0
  if (start < 0 || start >= text.length) return {ok:false, reason:'偏移超出内容范围，请从 0 开始。'}
  let end = Math.min(text.length, start + maxPage)
  if (/[\uD800-\uDBFF]/.test(text[end - 1])) end--
  return {ok:true, offset:start, next:end < text.length ? end : null, content:text.slice(start, end)}
}

function describe(data, args) {
  const key = args.key.trim()
  if (!key || key.length > 180) return {ok:false, reason:'请输入查询结果中的完整标识。'}
  const nodes = [...data.nodes, ...data.boundaries]
  const exact = [...nodes, ...data.actions, ...data.chapters].find(item => item.key === key)
  const doc = data.entries.find(e => e.id === key)
  const group = data.enums.find(e => 'enum:' + e.id === key)
  const match = exact || group || (doc && {...doc, path:data.docs.get(key)})
  if (match) {
    return {
      key, ...page(JSON.stringify(match, null, 2), args),
      ...(match.action ? {route:actionRoute(match)} : {}),
      note:'请按返回的 next 续读完整定义。目录本身不执行操作。'
    }
  }
  const choices = [
    ...data.actions.filter(a => a.action === key).map(a => ({key:a.key, title:a.title, entrypoint:a.entrypoint})),
    ...nodes.filter(n => String(n.definitionId) === key || n.name === key).map(n => ({key:n.key,name:n.name})),
  ]
  if (choices.length === 1) return describe(data, {...args, key:choices[0].key})
  return {ok:false, choices:choices.slice(0, 16), reason:choices.length ? '请指定具体章节或图种。' : '未找到标识，请先搜索。'}
}

function read(data, args) {
  const file = data.docs.get(args.key) || args.key
  if (!data.safe.has(file)) {
    return {ok:false, reason:'请使用返回的指南 ID、条目路径或下列手册。', handbooks:[...handbooks]}
  }
  return {path:file, ...page(readResource(file), args)}
}

const string = description => ({type:'string', description})
const integer = description => ({type:'integer', description})
const offset = integer('续读时传上次返回的 next。首次省略。')
const spec = [
  ['miliastra_find', '按千星奇域玩法、图种、症状查中文指南、操作与节点候选。',
    {query:string('描述一个具体目标，复杂问题分别查。'), limit:integer('每类返回 1 至 6 项，默认 3。'),
     graphKind:{...integer('只筛选对应图种的节点，可省略。'), enum:graphKinds}}, 'query', find],
  ['miliastra_describe', '查节点输入输出、动作参数、章节或枚举。动作的 route 指明脚本与请求字段。按返回的 next 续读。',
    {key:string('候选的完整 key，或 enum:编号。'), offset}, 'key', describe],
  ['miliastra_read', '阅读随包知识条目、冲突说明或工作流程。只读取随包指南。',
    {key:string('条目 ID 或路径。可用手册有 ' + [...handbooks].join('、') + '。'), offset}, 'key', read],
]

function valid(args, properties, required) {
  return !!args && typeof args === 'object' && !Array.isArray(args) && Object.hasOwn(args, required) &&
    Object.entries(args).every(([k,v]) => Object.hasOwn(properties, k) &&
      (properties[k].type === 'string' ? typeof v === 'string' : Number.isSafeInteger(v)))
}

export function apply(ctx) {
  let index
  for (const [toolName, description, properties, required, run] of spec) {
    // The DSH registry scopes registration and cleanup to the current preset.
    ctx.tools.register({
      name:toolName, description,
      parameters:{type:'object', properties, required:[required], additionalProperties:false},
      output:{
        schema:{type:'object', additionalProperties:true},
        render:(_args, result) => [{type:'text', text:JSON.stringify(result)}],
      },
      isConcurrencySafe:() => true,
      async execute(args, exec) {
        exec?.signal?.throwIfAborted()
        if (!valid(args, properties, required)) return {ok:false, reason:'请按工具声明核对参数类型和必填项。'}
        try {
          index ??= loadIndex()
          return run(index, args)
        } catch {
          return {ok:false, reason:'无法读取随包资料，请检查发行包完整性并运行 check.mjs。'}
        }
      }
    })
  }
}
