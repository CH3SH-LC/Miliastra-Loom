/** Self-test the release payload and query tools without loading a DSH profile. */
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { actionRoute, apply } from './index.js'
import { reviewedFiles } from './new-project.mjs'

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8')
const registry = new Map()
const tools = {register(tool) {
  assert(!registry.has(tool.name))
  registry.set(tool.name, tool)
}}

async function run(suffix, args, ok = true) {
  const tool = registry.get('miliastra_' + suffix)
  const result = await tool.execute(args, {signal:new AbortController().signal})
  assert.equal(result.ok, ok)
  const blocks = tool.output.render(args, result)
  assert.equal(blocks.length, 1)
  assert.equal(blocks[0].type, 'text')
  assert.deepEqual(JSON.parse(blocks[0].text), result)
  return result
}

async function collect(tool, key) {
  let text = ''
  for (;;) {
    const response = await run(tool, {key, offset:text.length})
    assert.equal(response.offset, text.length)
    assert(response.content.length > 0)
    text += response.content
    if (response.next === null) return text
    assert.equal(response.next, text.length)
  }
}

async function check() {
  const files = reviewedFiles()
  const json = name => JSON.parse(files.get(name))
  const metadata = JSON.parse(read('./package.json'))
  assert.equal(metadata.dsh.bundle.patch, './cordis.patch.yml')
  const patch = read('./cordis.patch.yml')
  assert.equal((patch.match(/^- /gm) || []).length, 1)
  assert(patch.startsWith('- insert:'))
  assert(patch.includes('id: preset-miliastra'))
  assert(patch.includes('name: dsh-miliastra'))
  assert.equal(JSON.parse(read('./locale/zh.json')).meta.title, '千星奇域')
  assert(JSON.parse(read('./locale/en.json')).meta.title)
  assert(read('./icon.svg').includes('<svg'))
  apply({tools})
  assert.deepEqual([...registry.keys()].sort(),
    ['miliastra_describe', 'miliastra_find', 'miliastra_read'])
  const entries = json('knowledge/MACHINE-INDEX.json').entries
  assert(entries.length > 0)
  const definitions = ['nodes', 'entries', 'actions', 'chapters']
    .flatMap(name => json('catalog/' + name + '.json'))
  const enums = json('catalog/enums.json')
  const routes = {call:0, export:0, reference:0, manual:0}
  for (const row of [...definitions, ...enums]) {
    const key = row.key ?? 'enum:' + row.id
    assert.deepEqual(JSON.parse(await collect('describe', key)), row)
    if (!row.action) continue
    const {route} = await run('describe', {key})
    assert(Object.hasOwn(routes, route.entrypoint))
    routes[route.entrypoint]++
    assert.equal(route.entrypoint, row.entrypoint)
    assert.deepEqual(route.requiredParams, row.schema.required || [])
    assert.equal(route.entrypoint === 'call', row.sdkCall)
    assert.equal(route.entrypoint === 'export', row.sdkExport)
    assert(route.guides.every(path => files.has(path)))
    if (route.entrypoint === 'manual') {
      assert.equal(route.script, null)
      assert.deepEqual(route.fields, [])
      continue
    }
    assert(files.has(route.script))
    assert.equal(route.fields.includes('base'), row.baseRequired)
    assert.equal(route.action ?? route.key, row.action)
    if (route.entrypoint === 'reference') {
      assert.equal(route.script, 'tools/reference.py')
      assert.equal(route.fields.includes('catalog'), row.artifact === 'reference' || row.action === 'world.center')
      assert.equal(route.op, undefined)
      assert.equal(route.saveFields, undefined)
    } else {
      assert.equal(route.script, 'tools/qx.py')
      assert.equal(route.op, route.entrypoint)
      assert.deepEqual(route.saveFields, row.sdkCall ? ['baseSha256','out'] : ['out'])
    }
  }
  for (const [query, expected] of [
    ['level.rename','call'], ['ui.lua.text','export'], ['world.load','reference'],
  ]) {
    const first = (await run('find', {query})).actions[0]
    assert.equal(first.action, query)
    assert.equal(first.entrypoint, expected)
    assert.equal((await run('describe', {key:first.key})).route.entrypoint, expected)
  }
  // The manual fallback also applies when every action in this release has an adapter.
  for (const entrypoint of ['manual', 'unknown']) {
    const fallback = actionRoute({entrypoint, schema:{}})
    assert.equal(fallback.entrypoint, 'manual')
    assert.equal(fallback.script, null)
  }
  for (const entry of entries) {
    const file = 'knowledge/' + entry.path
    assert.equal(await collect('read', entry.id), files.get(file).toString('utf8'))
  }
  const denied = await run('read', {key:'../package.json'}, false)
  assert(denied.handbooks.includes('workflow/README.md'))
  for (const path of denied.handbooks) {
    assert.equal(await collect('read', path), files.get(path).toString('utf8'))
  }
  const hits = await run('find', {query:'玩家靠近物件后选择交互', graphKind:20000, limit:6})
  assert(hits.actions.some(a => a.action === 'entity.options'))
  assert(hits.nodes.some(n => n.key === '307:20000'))
  assert(hits.nodes.every(n => n.key.endsWith(':20000')))
  const guide = (await run('find', {query:entries[0].title})).entries[0]
  assert(guide)
  assert.equal((await run('read', {key:guide.id})).path, guide.path)
  assert((await run('describe', {key:'level.rename'})).content)
  await run('find', {query:' ', limit:8}, false)
  await run('find', {query:123}, false)
  await run('find', {query:'关卡', graphKind:1}, false)
  await run('describe', {key:'307:20000', offset:-1}, false)
  await run('read', {key:'knowledge/../LICENSE'}, false)
  await run('read', {key:'tools/qx.py'}, false)
  return {ok:true, version:metadata.version, files:files.size, tools:registry.size,
    records:definitions.length + enums.length, routes, guides:entries.length, manuals:denied.handbooks.length}
}

try {
  console.log(JSON.stringify(await check()))
} catch {
  console.error('自检失败。请检查是否完整解压、文件摘要是否匹配、工具与资料版本是否相同。')
  process.exitCode = 1
}
