"""Putting two sets of changes to one JSON document together (12.63), for json_store.

`merge(base, mine, theirs)`: base is what both started from. Something only one side changed keeps that change;
something both changed keeps mine (the later save). Lists of things with ids go by id; other lists go by what's in
them. Something one side deleted stays deleted, unless the other side changed it meanwhile.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

_GONE = object()


def _keys(items: list[Any]) -> list[str]:
    """A name for each item: its id, or else what it says (with a number when the same thing is there twice)."""
    by_id = all(isinstance(i, dict) and isinstance(i.get("id"), (str, int)) for i in items)
    if by_id and len({str(i["id"]) for i in items}) == len(items):
        return [f"id:{i['id']}" for i in items]
    seen: Counter[str] = Counter()
    out = []
    for i in items:
        text = json.dumps(i, sort_keys=True, ensure_ascii=False)
        seen[text] += 1
        out.append(f"{text}#{seen[text]}")
    return out


def _pick(base: Any, mine: Any, theirs: Any) -> Any:
    if mine == theirs or theirs == base:
        return mine
    if mine == base:
        return theirs
    if mine is _GONE:  # I deleted what they changed: keep their work
        return theirs
    if theirs is _GONE:
        return mine
    return merge(base, mine, theirs)


def _lists(base: list[Any], mine: list[Any], theirs: list[Any]) -> list[Any]:
    if any(isinstance(i, list) for i in [*base, *mine, *theirs]) or (
            not any(isinstance(i, dict) for i in [*base, *mine, *theirs]) and len(base) == len(mine) == len(theirs)):
        return mine  # positions mean something (a set of numbers, a pair): mixing two would make nonsense
    if len({_kind(x) for x in (base, mine, theirs) if x}) > 1:
        return mine
    b, m, t = (dict(zip(_keys(x), x)) for x in (base, mine, theirs))
    order = list(m)
    if [k for k in order if k in b] == [k for k in b if k in m]:  # I didn't reorder: go by theirs, then add mine
        order = [k for k in t if k in m or k not in b or b[k] != t[k]]
        front = _front(list(m), b)
        order = [k for k in front if k not in t] + order + [k for k in m if k not in t and k not in front]
    else:
        front = _front(list(t), b)
        extra = [k for k in t if k not in m]
        order = [k for k in extra if k in front] + order + [k for k in extra if k not in front]
    out = []
    for k in order:
        item = _pick(b.get(k, _GONE), m.get(k, _GONE), t.get(k, _GONE))
        if item is not _GONE:
            out.append(item)
    # A list that rolls (the last 200: each save adds one and drops the oldest) keeps to its length.
    most = max(len(mine), len(theirs), len(base))
    if len(out) > most and base:
        first, last = next(iter(b)), next(reversed(b))
        if first not in m and first not in t and len(m) >= len(b):
            return out[-most:]
        if last not in m and last not in t and len(m) >= len(b):
            return out[:most]
    return out


def _kind(items: list[Any]) -> bool:
    return _keys(items)[0].startswith("id:")


def _front(keys: list[str], base: dict[str, Any]) -> list[str]:
    """What was added before the first thing that was already there (a newest-first list)."""
    first = next((i for i, k in enumerate(keys) if k in base), None)
    return [] if not first else keys[:first]


def merge(base: Any, mine: Any, theirs: Any) -> Any:
    if mine == theirs or theirs == base:
        return mine
    if mine == base:
        return theirs
    if isinstance(mine, dict) and isinstance(theirs, dict):
        base = base if isinstance(base, dict) else {}
        out = {}
        for k in [*mine, *(k for k in theirs if k not in mine)]:
            v = _pick(base.get(k, _GONE), mine.get(k, _GONE), theirs.get(k, _GONE))
            if v is not _GONE:
                out[k] = v
        return out
    if isinstance(mine, list) and isinstance(theirs, list):
        return _lists(base if isinstance(base, list) else [], mine, theirs)
    return mine


def distance(a: Any, b: Any) -> int:
    """How many things differ: which copy a change was made from."""
    if a == b:
        return 0
    if isinstance(a, dict) and isinstance(b, dict):
        return sum(distance(a.get(k, _GONE), b.get(k, _GONE)) for k in {*a, *b})
    if isinstance(a, list) and isinstance(b, list):
        x, y = dict(zip(_keys(a), a)), dict(zip(_keys(b), b))
        return sum(distance(x.get(k, _GONE), y.get(k, _GONE)) for k in {*x, *y})
    return 1
