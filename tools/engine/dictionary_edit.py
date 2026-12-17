from __future__ import annotations
import hashlib
from dataclasses import dataclass
import gil_container as g
WIRE_VARINT = g.WIRE_VARINT
WIRE_LENGTH = g.WIRE_LENGTH
MAP_KEY_FIELD = 1
MAP_VALUE_FIELD = 2


class DictionaryError(ValueError):
    pass


@dataclass(frozen=True)
class Node:
    number: int
    wire: int
    value: int | None
    data: bytes | None
    start: int
    vstart: int
    vend: int
    index: int

    @property
    def end(self) -> int:
        return self.vend


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(buf):
            raise DictionaryError('varint runs off the end of the buffer')
        byte = buf[pos]
        pos += 1
        result |= (byte & 127) << shift
        if not byte & 128:
            return (result, pos)
        shift += 7
        if shift > 63:
            raise DictionaryError('varint longer than 10 bytes')


def read_nodes(buf: bytes) -> list[Node]:
    nodes: list[Node] = []
    pos = 0
    seen: dict[int, int] = {}
    while pos < len(buf):
        start = pos
        key, pos = _read_varint(buf, pos)
        number, wire = (key >> 3, key & 7)
        if number == 0:
            raise DictionaryError(f'field number 0 at offset {start}')
        index = seen.get(number, 0)
        seen[number] = index + 1
        if wire == WIRE_VARINT:
            vstart = pos
            value, pos = _read_varint(buf, pos)
            nodes.append(Node(number, wire, value, None, start, vstart, pos, index))
        elif wire == WIRE_LENGTH:
            length, pos = _read_varint(buf, pos)
            if pos + length > len(buf):
                raise DictionaryError(f'field {number} claims {length} bytes, only {len(buf) - pos} left')
            nodes.append(Node(number, wire, None, buf[pos:pos + length], start, pos, pos + length, index))
            pos += length
        elif wire == 1:
            if pos + 8 > len(buf):
                raise DictionaryError(f'field {number} truncated 64-bit value')
            nodes.append(Node(number, wire, int.from_bytes(buf[pos:pos + 8], 'little'), None, start, pos, pos + 8, index))
            pos += 8
        elif wire == 5:
            if pos + 4 > len(buf):
                raise DictionaryError(f'field {number} truncated 32-bit value')
            nodes.append(Node(number, wire, int.from_bytes(buf[pos:pos + 4], 'little'), None, start, pos, pos + 4, index))
            pos += 4
        else:
            raise DictionaryError(f'field {number} has reserved wire type {wire}')
    return nodes


def parse_site(site: str) -> list[tuple[int, int]]:
    if not site:
        raise DictionaryError('empty site')
    out: list[tuple[int, int]] = []
    for raw in site.split('.'):
        if '[' in raw:
            num_s, idx_s = raw.rstrip(']').split('[')
            num, idx = (int(num_s), int(idx_s))
        else:
            num, idx = (int(raw), 0)
        if num < 1 or idx < 0:
            raise DictionaryError(f'bad site token {raw!r}')
        out.append((num, idx))
    return out


def site_string(tokens: list[tuple[int, int]]) -> str:
    return '.'.join((f'{n}[{i}]' if i else str(n) for n, i in tokens))


def _descend(payload: bytes, tokens: list[tuple[int, int]]):
    buf, base = (payload, 0)
    deepest: Node | None = None
    for number, index in tokens[:-1]:
        nodes = [n for n in read_nodes(buf) if n.number == number and n.wire == WIRE_LENGTH]
        if index >= len(nodes):
            raise DictionaryError(f'site {site_string(tokens)}: field {number}[{index}] has no value ({len(nodes)} occurrence(s))')
        deepest = nodes[index]
        buf = deepest.data or b''
    entry_number = tokens[-1][0]
    entries = [n for n in read_nodes(buf) if n.number == entry_number]
    return (deepest, buf, entries)


def _entry_pairs(entry: Node) -> tuple[int, int]:
    if entry.wire != WIRE_LENGTH:
        raise DictionaryError('map entry is not length-delimited')
    key, value = (0, None)
    for child in read_nodes(entry.data or b''):
        if child.number == MAP_KEY_FIELD and child.wire == WIRE_VARINT:
            key = child.value or 0
        elif child.number == MAP_VALUE_FIELD and child.wire == WIRE_VARINT:
            value = child.value
    if value is None:
        raise DictionaryError(f'entry for key {key} carries no integer value')
    return (key, value)


@dataclass
class Entry:
    key: int
    value: int
    offset: int
    length: int
    sha256: str


@dataclass
class Table:
    site: str
    entryCount: int
    offset: int
    entries: list[Entry]


def read_table(blob: bytes, site: str) -> Table:
    container = g.decode_container(blob)
    payload = container.payload
    tokens = parse_site(site)
    deepest, _holder, entries = _descend(payload, tokens)
    base = deepest.vstart if deepest is not None else 0
    rows: list[Entry] = []
    for entry in entries:
        key, value = _entry_pairs(entry)
        rows.append(Entry(key, value, base + entry.start, entry.vend - entry.start, hashlib.sha256(entry.data or b'').hexdigest()))
    offset = rows[0].offset if rows else 0
    return Table(site=site, entryCount=len(rows), offset=offset, entries=rows)


def _enc_field(number: int, data: bytes) -> bytes:
    return g.write_varint(number << 3 | WIRE_LENGTH) + g.write_varint(len(data)) + data


def _enc_varint_field(number: int, value: int) -> bytes:
    return g.write_varint(number << 3 | WIRE_VARINT) + g.write_varint(value)


def _enc_entry(entry_number: int, key: int, value: int) -> bytes:
    inner = b'' if key == 0 else _enc_varint_field(MAP_KEY_FIELD, key)
    inner += _enc_varint_field(MAP_VALUE_FIELD, value)
    return g.write_varint(entry_number << 3 | WIRE_LENGTH) + g.write_varint(len(inner)) + inner


def _rebuild(buf: bytes, tokens: list[tuple[int, int]], entries: list[bytes]) -> bytes:
    nodes = read_nodes(buf)
    number, index = tokens[0]
    if len(tokens) == 1:
        out = bytearray()
        placed = False
        for node in nodes:
            if node.number == number and node.wire == WIRE_LENGTH:
                if not placed:
                    for raw in entries:
                        out += raw
                    placed = True
                continue
            out += buf[node.start:node.end]
        if not placed:
            for raw in entries:
                out += raw
        return bytes(out)
    out = bytearray()
    hit = 0
    replaced = False
    for node in nodes:
        if node.number == number and node.wire == WIRE_LENGTH:
            if hit == index:
                out += _enc_field(number, _rebuild(node.data or b'', tokens[1:], entries))
                replaced = True
            else:
                out += buf[node.start:node.end]
            hit += 1
        else:
            out += buf[node.start:node.end]
    if not replaced:
        raise DictionaryError(f'site descent lost field {number}[{index}] while rebuilding')
    return bytes(out)


@dataclass
class Edit:
    blob: bytes
    operation: str
    site: str
    key: int
    value: int
    entryCountBefore: int
    entryCountAfter: int
    sizeBefore: int
    sizeAfter: int
    entryShaBefore: str | None
    entryShaAfter: str


def _rewrite(blob: bytes, site: str, new_entries: list[bytes]) -> bytes:
    container = g.decode_container(blob)
    payload = _rebuild(container.payload, parse_site(site), new_entries)
    return g.encode_container(g.Container(subtype=container.subtype, payload=payload, version=container.version, magic=container.magic, trailer=container.trailer))


def _entry_raw(buf: bytes, node: Node) -> bytes:
    return buf[node.start:node.end]


def update_entry(blob: bytes, site: str, key: int, value: int) -> Edit:
    before = read_table(blob, site)
    tokens = parse_site(site)
    entry_number = tokens[-1][0]
    deepest, holder, entries = _descend(g.decode_container(blob).payload, tokens)
    new_raw: list[bytes] = []
    found = False
    for node in entries:
        k, v = _entry_pairs(node)
        if k == key:
            found = True
            kids = read_nodes(node.data or b'')
            inner = bytearray()
            wrote = False
            for kid in kids:
                if kid.number == MAP_VALUE_FIELD and kid.wire == WIRE_VARINT:
                    inner += _enc_varint_field(MAP_VALUE_FIELD, value)
                    wrote = True
                else:
                    inner += (node.data or b'')[kid.start:kid.end]
            if not wrote:
                inner += _enc_varint_field(MAP_VALUE_FIELD, value)
            new_raw.append(_enc_field(entry_number, bytes(inner)))
            old_sha = hashlib.sha256(node.data or b'').hexdigest()
        else:
            new_raw.append(_entry_raw(holder, node))
    if not found:
        raise DictionaryError(f'key {key} is not present at site {site}; use --op insert')
    new_blob = _rewrite(blob, site, new_raw)
    after = read_table(new_blob, site)
    if after.entryCount != before.entryCount:
        raise DictionaryError(f'entry count changed {before.entryCount} -> {after.entryCount} during update')
    hit = [e for e in after.entries if e.key == key]
    if len(hit) != 1 or hit[0].value != value:
        raise DictionaryError(f'read-back of key {key} does not show value {value}')
    return Edit(blob=new_blob, operation='update', site=site, key=key, value=value, entryCountBefore=before.entryCount, entryCountAfter=after.entryCount, sizeBefore=len(blob), sizeAfter=len(new_blob), entryShaBefore=old_sha, entryShaAfter=hit[0].sha256)


def insert_entry(blob: bytes, site: str, key: int, value: int) -> Edit:
    if key < 1:
        raise DictionaryError('insert needs a positive key (key 0 is the implicit default)')
    if value < 0:
        raise DictionaryError('value must be non-negative')
    before = read_table(blob, site)
    if any((e.key == key for e in before.entries)):
        raise DictionaryError(f'key {key} already present at site {site}; use --op update')
    tokens = parse_site(site)
    entry_number = tokens[-1][0]
    _deepest, holder, entries = _descend(g.decode_container(blob).payload, tokens)
    new_raw = [_entry_raw(holder, node) for node in entries]
    new_raw.append(_enc_entry(entry_number, key, value))
    new_blob = _rewrite(blob, site, new_raw)
    after = read_table(new_blob, site)
    hit = [e for e in after.entries if e.key == key]
    if len(hit) != 1 or hit[0].value != value:
        raise DictionaryError(f'read-back of inserted key {key} does not show value {value}')
    if after.entryCount != before.entryCount + 1:
        raise DictionaryError(f'entry count {before.entryCount} -> {after.entryCount}, expected +1')
    return Edit(blob=new_blob, operation='insert', site=site, key=key, value=value, entryCountBefore=before.entryCount, entryCountAfter=after.entryCount, sizeBefore=len(blob), sizeAfter=len(new_blob), entryShaBefore=None, entryShaAfter=hit[0].sha256)
