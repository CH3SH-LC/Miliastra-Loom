import json
import hashlib
from pathlib import Path
from contracts import load

from functools import lru_cache

@lru_cache(maxsize=1)
def nodes():
    records = load('recipes')
    public = json.loads((Path(__file__).resolve().parents[2] / 'catalog' / 'nodes.json').read_bytes())
    for row in public:
        entry = records.get(row['key'])
        if entry is not None:
            entry['purpose'] = row.get('purpose') or row['name']
            entry['source'] = 'catalog/nodes.json'
    return records

def enum_groups():
    return load('selectors')['groups']

def demand(test, message):
    if not test:
        raise ValueError(message)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False)

def rel(path):
    return path.relative_to(Path(__file__).resolve().parents[2]).as_posix()
