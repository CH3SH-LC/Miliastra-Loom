"""为千星奇域知识库生成目录、查找条目或检查交叉引用。仅依赖 Python 标准库。"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOPICS = '关卡与文件 地形与布景 节点与接口 移动与环境 交互与界面 背包与交易 职业与技能 造物与战斗 玩法与结算 检索与验证'.split()
SLUG = r'[a-z0-9]+(?:-[a-z0-9]+)*'
LINK = re.compile(r'\[([^\]]+)\]\((?:entries/)?(' + SLUG + r')\.md\)')
KEYS = {'主题', '常见提问', '关键词', '节点', '操作', '另见'}


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    ensure(path.resolve().is_relative_to(ROOT), '目录以外的文件')
    data = path.read_bytes()
    ensure(not data.startswith(b'\xef\xbb\xbf') and b'\r' not in data and data.endswith(b'\n'),
           path.name + ' 需要 UTF-8 无 BOM、LF 并保留末尾换行')
    return data.decode('utf-8')


def parse_entry(path):
    source = read(path)
    ensure(re.fullmatch(SLUG, path.stem), '请使用英文小写字母、数字和短横线命名')
    intro, steps, review, meta = re.split(r'\n\n## (?:操作与输入|排错与验收|检索线索)\n\n', source)
    title, summary = intro.split('\n\n', 1)
    ensure(title.startswith('# ') and '\n' not in title + summary, '标题和摘要各占一行')
    ensure(all(s.strip() for s in [title[2:], summary, steps, review]), '请补齐正文')
    fields = {}
    for line in meta.splitlines():
        kind, value = line.removeprefix('- ').split(' ', 1)
        ensure(line.startswith('- ') and kind in KEYS and value.strip() and kind not in fields, '检索线索格式有误')
        fields[kind] = value
    ensure(KEYS - {'节点', '操作'} <= fields.keys(), '缺少检索线索')
    ensure(fields['主题'] in TOPICS, '未识别的主题')
    links = re.split(r'(?<=\))、', fields['另见'])
    ensure(all(LINK.fullmatch(x) and '(entries/' not in x for x in links), '另见链接无效')
    record = {
        'id': path.stem, 'title': title[2:], 'topic': fields['主题'],
        'path': path.relative_to(ROOT).as_posix(), 'summary': summary,
        'questions': fields['常见提问'].split(' / '),
        'keywords': fields['关键词'].split(),
        'nodes': fields.get('节点', '').replace('`', '').split(),
        'actions': fields.get('操作', '').replace('`', '').split(),
        'related': [slug for _, slug in LINK.findall(fields['另见'])],
    }
    for key in ('questions', 'keywords', 'nodes', 'actions', 'related'):
        values = record[key]
        ensure(len(set(values)) == len(values) and all(x.strip() for x in values), key + ' 重复或为空')
    ensure(all(re.fullmatch(r'[0-9]+:[0-9]+', n) for n in record['nodes']), '节点需要定义编号和图种')
    ensure(all(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+', a) for a in record['actions']), '操作名有误')
    ensure(path.stem not in record['related'], '条目指向自身')
    return record


def collect():
    records = []
    for path in sorted((ROOT / 'entries').glob('*.md')):
        try:
            records.append(parse_entry(path))
        except ValueError as exc:
            raise ValueError(f'{path.name} {exc}') from exc
    ensure(records, '缺少条目')
    titles = {r['id']: r['title'] for r in records}
    ensure(len(set(titles.values())) == len(records), '标题重复')
    conflicts = read(ROOT / 'CONFLICTS.md')
    cases = [line for line in conflicts.splitlines() if line.startswith('| ')][2:]
    ensure(cases and all(len(LINK.findall(line)) == 1 and '(entries/' in line for line in cases), '请检查故障表链接')
    for name in ['CONFLICTS.md'] + [r['path'] for r in records]:
        for label, slug in LINK.findall(read(ROOT / name)):
            ensure(titles.get(slug) == label, f'{name} 中的链接 {slug} 不存在或标题不符')
    return records, len(cases)


def outputs(records, count):
    headings = [
        '# 千星奇域开发知识库', '',
        f'本手册包含 {len(records)} 篇使用指南与 [故障速查表](CONFLICTS.md)中的 {count} 个排错场景。可按下方问题阅读，或用本地脚本按自然语言、节点编号和操作名检索。', '',
        '## 从一个需求开始', '',
        '1. 第一次操作请读[从自己的关卡开始](entries/entry-points.md)，保留可重开的原始文件。',
        '2. 例如要实现“走近物件就能买东西”，先查[靠近物件弹出选项](entries/proximity-menu.md)，再按商店入口和背包归属拆开验证。',
        '3. 先了解[证据边界](entries/evidence-levels.md)。每篇的“操作与输入”给出所需对象和条件，“排错与验收”说明应观察什么。', '',
        '节点以“定义编号:图种”定位。操作名用于在配套接口目录中查定义。文中步骤包含编辑器手动操作和设计建议，具体自动化能力请核对目标版本的支持范围。离线一致性检查无法证明联机运行效果。', '',
        '## 离线检索与维护', '',
        '使用 Python 3.10 或更高版本，在本目录执行以下命令。第一条按问题查找，第二条检查链接与目录一致性。', '',
        '```sh', 'python -I -S -B -X utf8 index.py find "靠近物件弹出商店选项" --limit 3',
        'python -I -S -B -X utf8 index.py check', '```', '',
        '修改 `entries/` 内的 Markdown 源文件时请保持现有分节、标题和单行摘要。文件名使用稳定的英文短语，单词间加短横线。提问用 ` / ` 分隔，关键词用空格分隔，“另见”链接用顿号分隔。没有适用节点或操作时省去对应行。只使用自拟示例。', '',
        '更新后运行 `python -I -S -B -X utf8 index.py rebuild`，再运行 `check`。生成物为本目录页与 [机器索引](MACHINE-INDEX.json)。脚本只读本目录中的资料，重建仅覆盖两个索引文件。检查范围是文档结构和引用，节点参数还需对照配套目录。', '',
    ]
    for topic in TOPICS:
        group = [r for r in records if r['topic'] == topic]
        if not group:
            continue
        headings += ['## ' + topic, '', '| 想解决的问题 | 指南 |', '| --- | --- |']
        for row in group:
            headings.append(f"| {row['questions'][0]} | [{row['title']}]({row['path']}) |")
        headings.append('')
    machine = {'schemaVersion': 1, 'entries': records}
    return {
        'INDEX.md': '\n'.join(headings),
        'MACHINE-INDEX.json': json.dumps(machine, ensure_ascii=False, indent=2) + '\n',
    }


def tokens(text):
    result = set()
    for term in re.findall(r'[a-z0-9_.:]+|[\u3400-\u9fff]+', text.lower()):
        result.add(term)
        if term[0] >= '\u3400':
            result.update(term[i:i+2] for i in range(len(term)-1))
    return result


def find(records, query, limit):
    query = query.strip().lower()
    ensure(query and 1 <= limit <= 100, '请输入检索词，结果数应在 1 到 100 之间')
    keys = tokens(query)
    ranking = []
    for row in records:
        score = 0
        for field, weight in (('title', 5), ('questions', 4), ('keywords', 4), ('summary', 2), ('nodes', 6), ('actions', 6), ('id', 6)):
            value = row[field]
            value = (value if isinstance(value, str) else ' '.join(value)).lower()
            score += weight * (len(keys & tokens(value)) + 5 * (query in value))
        if score:
            ranking.append((score, row))
    return [row for score, row in sorted(ranking, key=lambda pair: -pair[0])[:limit]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='cmd', required=True)
    commands.add_parser('rebuild')
    commands.add_parser('check')
    search = commands.add_parser('find')
    search.add_argument('query')
    search.add_argument('--limit', type=int, default=3)
    args = parser.parse_args()
    records, count = collect()
    if args.cmd == 'find':
        return {'results': find(records, args.query, args.limit)}
    for name, content in outputs(records, count).items():
        target = ROOT / name
        ensure(not target.is_symlink(), '索引不能是符号链接')
        if args.cmd == 'rebuild':
            target.write_bytes(content.encode('utf-8'))
        else:
            ensure(read(target) == content, f'索引 {name} 需要重建')
    return {'ok': True, 'entries': len(records), 'cases': count}


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as err:
        print(json.dumps({'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
