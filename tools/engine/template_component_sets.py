from __future__ import annotations
import entity_geometry as eg


def signature_of(record: eg.EntityRecord) -> tuple[tuple[int, int | None, int | None], ...]:
    triples = {(c.group, c.kind, c.payload_field) for c in record.components}
    return _sort_triples(triples)


def _sort_triples(triples) -> tuple[tuple[int, int | None, int | None], ...]:

    def key(t):
        group, kind, payload = t
        return (group, -1 if kind is None else kind, -1 if payload is None else payload)
    return tuple(sorted(triples, key=key))
