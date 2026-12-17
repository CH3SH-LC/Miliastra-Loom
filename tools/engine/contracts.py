from functools import lru_cache
import json
from pathlib import Path

@lru_cache(maxsize=7)
def load(name):
    if name not in {'specifications','types','selectors','extensions','recipes','pins','actions'}:
        raise KeyError(name)
    return json.loads(Path(__file__).with_name(name + '.json').read_bytes())

def pairs(rows):
    return {tuple(k):v for k,v in rows}
