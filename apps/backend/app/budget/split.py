"""Splitting the budget between incomes (11.12): who puts how much towards the expenses, savings and spending.

Choose the income sources to share it (all of them, or some: say both pays but not the car allowance) and how:

- **blocks** (11.13, the default): Expenses as one block, Spending as one block, and each savings type on its own.
  Each block goes to one income, the assignment closest to everyone paying the same share of their income, and then
  (12.54) as few lines as can be are split between the incomes, spending first, so everyone pays exactly that share.
  A block can instead be shared, weighted by income, or given to one income whole. Relocation is shared unless it's
  turned off, and (12.56) only between the salaries, each person's main pay, not a car allowance or other extras;
- **income**: everyone puts in the same share of what they earn, so a bigger income pays more;
- **equal**: everyone puts in the same amount;
- **lines**: each line goes whole to one source (fewer transfers: "Sam pays the rent, Alex pays the power"),
  balanced as close as whole lines allow to the in-proportion amounts.

**Personal lines** go to their owner whatever the method: a line naming one source's owner ("Sam", "Gym - Sam",
"Phone - Alex") is suggested, and any line can be given to a source or left shared. The method still
balances the whole: what someone already pays personally counts towards their share, and the shared lines make up the
rest.

For each source: the total, per month and per its own pay (Alex's pay is fortnightly), by section and line, the share
of its income it takes, and what's left. The chosen split is kept (budget-split.json) with a fingerprint of the
budget it was worked out on; when the budget changes, the split says what changed and **Redo** works it out again
with the same choices.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.budget import service
from app.services import json_store

METHODS = ("blocks", "income", "equal", "lines")
RULES = ("auto", "shared")  # a block's rule: one of these, or an income's id
SHARED_BY_DEFAULT = re.compile(r"relocat", re.I)  # 11.13: Relocation is shared between the incomes by default
SEARCH_LIMIT = 200_000  # assignments tried in full before falling back to biggest-first
EXPENSE_COST = 0.15  # splitting a bill is as bad as moving this share of the budget: spending and savings split first
ENGINE = 3  # 12.54 (2): blocks come out exact. 12.56 (3): Relocation is shared by the salaries only
SECTION_LABEL = {"expenses": "Expenses", "savings": "Savings", "spending": "Spending"}


def _path():
    return json_store.data_path("SIRISOS_BUDGET_SPLIT_PATH", "budget-split.json")


def owner(source: dict[str, Any]) -> str:
    """Whose income a source is, from its name: "Sam's Pay" is Sam's, and so is "Sam pay". "Car Allowance" is
    nobody's, so a line like "Car Insurance" isn't taken as personal to it."""
    name = str(source.get("name") or "").strip()
    m = re.match(r"^([A-Za-z][\w-]*)(?:'s|’s)\s", name + " ") or re.match(r"^([A-Za-z][\w-]*)\s+(?:pay|salary|wages?|income)\b", name, re.I)
    return m.group(1).lower() if m else ""


def _lines(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [{**line, "section": s, "monthly": round(service.monthly(line), 2)}
            for s in service.SECTIONS for line in (doc.get("sections") or {}).get(s, []) if service.monthly(line) > 0]


def suggested_personal(doc: dict[str, Any], sources: list[dict[str, Any]]) -> dict[str, str]:
    """Spending and savings lines named after a source's owner: {line id: source id}."""
    owners = {owner(s): s["id"] for s in sources if owner(s)}
    out = {}
    for line in _lines(doc):
        # "Sam", "Gym - Sam", "Phone (Alex)", "Alex's lunches": a line naming exactly one owner is theirs
        words = set(re.findall(r"[a-z][\w-]*", line["name"].lower().replace("’", "'").replace("'s", "")))
        named = [o for o in owners if o in words]
        if len(named) == 1:
            out[line["id"]] = owners[named[0]]
    return out


def fingerprint(doc: dict[str, Any]) -> str:
    keep = {"income": [(i["id"], i["amount"], i["every"], *([True] if i.get("four_weeks") else [])) for i in doc.get("income") or []],
            "lines": [(s, line["id"], line["name"], line["amount"], line["every"]) for s in service.SECTIONS
                      for line in (doc.get("sections") or {}).get(s, [])]}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:16]


def _snapshot(doc: dict[str, Any]) -> dict[str, Any]:
    return {"income": {i["id"]: {"name": i["name"], "monthly": round(service.monthly(i), 2)} for i in doc.get("income") or []},
            "lines": {line["id"]: {"name": line["name"], "monthly": line["monthly"], "section": line["section"]} for line in _lines(doc)}}


def changes(before: dict[str, Any], doc: dict[str, Any]) -> list[str]:
    """What changed in the budget since a split was made, in words."""
    now = _snapshot(doc)
    out: list[str] = []
    for kind, label in (("income", "income"), ("lines", "line")):
        old, new = before.get(kind) or {}, now[kind]
        for k, v in new.items():
            if k not in old:
                out.append(f"{v['name']} added (${v['monthly']:,.0f} a month)")
            elif abs(old[k]["monthly"] - v["monthly"]) >= 0.5:
                out.append(f"{v['name']} {'up' if v['monthly'] > old[k]['monthly'] else 'down'} from ${old[k]['monthly']:,.0f} to ${v['monthly']:,.0f} a month")
            elif old[k]["name"] != v["name"]:
                out.append(f"{old[k]['name']} renamed {v['name']}")
        out += [f"{v['name']} removed" for k, v in old.items() if k not in new]
    return out[:12]


def blocks_of(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Expenses as one block, Spending as one, and each savings line on its own (11.13)."""
    lines = _lines(doc)
    out = []
    for section in ("expenses", "spending"):
        mine = [line for line in lines if line["section"] == section]
        if mine:
            out.append({"key": section, "name": SECTION_LABEL[section], "monthly": round(sum(x["monthly"] for x in mine), 2),
                        "lines": [x["id"] for x in mine]})
    out += [{"key": x["id"], "name": x["name"], "monthly": x["monthly"], "lines": [x["id"]]} for x in lines if x["section"] == "savings"]
    return out


def _between_salaries(block: dict[str, Any]) -> bool:
    return block["key"] not in ("expenses", "spending") and bool(SHARED_BY_DEFAULT.search(block["name"]))


def salaries(sources: list[dict[str, Any]]) -> list[str]:
    """Each person's main pay (12.56): the biggest income named after them. All the incomes when fewer than two people
    are named."""
    main: dict[str, dict[str, Any]] = {}
    for s in sources:
        who = owner(s)
        if who and (who not in main or service.monthly(s) > service.monthly(main[who])):
            main[who] = s
    keep = {s["id"] for s in main.values()}
    return [s["id"] for s in sources if len(keep) < 2 or s["id"] in keep]


def default_rules(doc: dict[str, Any]) -> dict[str, str]:
    return {b["key"]: "shared" for b in blocks_of(doc) if _between_salaries(b)}


def _assign(sizes: list[float], room: dict[str, float], soft: list[bool] | None = None) -> list[str]:
    """Each block to one income, so that what each pays is as close as can be to its target (`room`: target less
    what it already pays). With `soft` (which blocks have lines that are fine to split), the assignment that leaves the
    least to split, bills last. Every assignment is tried when there are few enough; otherwise biggest block first."""
    ids = list(room)
    bill_cost = EXPENSE_COST * sum(sizes)
    if not sizes:
        return []
    if len(ids) ** len(sizes) <= SEARCH_LIMIT:
        from itertools import product

        best, best_cost = None, float("inf")
        for combo in product(range(len(ids)), repeat=len(sizes)):
            load = dict.fromkeys(ids, 0.0)
            for size, who in zip(sizes, combo):
                load[ids[who]] += size
            if soft is None:
                cost = sum((room[i] - load[i]) ** 2 for i in ids)
            else:
                easy = dict.fromkeys(ids, 0.0)
                for size, who, ok in zip(sizes, combo, soft):
                    easy[ids[who]] += size if ok else 0.0
                over = {i: load[i] - room[i] for i in ids}
                cost = sum(v + (bill_cost if v > easy[i] + 0.01 else 0.0) for i, v in over.items() if v > 0.005)
            if cost < best_cost - 1e-6:
                best, best_cost = combo, cost
        return [ids[w] for w in best]  # type: ignore[union-attr]
    left = dict(room)
    out: list[str] = [""] * len(sizes)
    for n in sorted(range(len(sizes)), key=lambda k: -sizes[k]):
        who = max(ids, key=lambda i: (left[i], -ids.index(i)))
        out[n] = who
        left[who] -= sizes[n]
    return out


def _targets(weight: dict[str, float], fixed: dict[str, float], total: float) -> dict[str, float]:
    """What each income should pay in all: the same share of each, unless what's been given to one is already more
    than that. Then it pays just that, and the others share the rest the same way."""
    active = dict(weight)
    out = dict(fixed)
    while active:
        pool = total - sum(v for i, v in fixed.items() if i not in active)
        fair = {i: pool * w / sum(active.values()) for i, w in active.items()}
        too_much = [i for i in active if fixed[i] > fair[i] + 0.005]
        if not too_much:
            return {**out, **fair}
        for i in too_much:
            active.pop(i)
    return out


def _cents(amounts: dict[str, float]) -> dict[str, int]:
    """Amounts in whole cents that still add up to the same total."""
    out = {i: int(v * 100 + 1e-6) for i, v in amounts.items()}
    short = round(sum(amounts.values()) * 100) - sum(out.values())
    for i in sorted(out, key=lambda k: out[k] - amounts[k] * 100)[:max(0, short)]:
        out[i] += 1
    return out


def _even_out(alloc: dict[str, dict[str, int]], movable: dict[str, dict[str, Any]], target: dict[str, int], owners: dict[str, str]) -> None:
    """Move lines from the incomes paying too much to those paying too little until each pays exactly its target (all in
    cents). Each move is a part of one line where it can be, so at most one line fewer than there are incomes is split:
    spending first, then savings, then a bill, preferring the receiving person's own line and the smallest that does."""
    def over(i: str) -> int:
        return sum(alloc[i].values()) - target[i]

    def give(a: str, b: str, lid: str, cents: int) -> None:
        alloc[a][lid] -= cents
        alloc[b][lid] = alloc[b].get(lid, 0) + cents
        if not alloc[a][lid]:
            del alloc[a][lid]

    for _ in range(len(alloc) * 2):
        a, b = max(alloc, key=over), min(alloc, key=over)
        amount = min(over(a), -over(b))
        if amount <= 0:
            return
        mine = {lid: c for lid, c in alloc[a].items() if lid in movable}
        easy = {lid: c for lid, c in mine.items() if movable[lid]["section"] != "expenses"}
        rank = {"spending": 0, "savings": 1, "expenses": 2}

        def one(lines: dict[str, int]) -> str | None:
            fits = [lid for lid, c in lines.items() if c >= amount]
            return min(fits, key=lambda lid: (lines[lid] != amount, lines[lid] == round(movable[lid]["monthly"] * 100),  # whole, or split already
                                              rank[movable[lid]["section"]], owners.get(lid) != b, lines[lid], lid)) if fits else None

        pick = one(easy)
        if pick is None and sum(easy.values()) < amount:
            pick = one(mine)
        if pick is not None:
            give(a, b, pick, amount)
            continue
        pool = easy if sum(easy.values()) >= amount else mine
        left = amount
        for lid, c in sorted(pool.items(), key=lambda kv: (rank[movable[kv[0]]["section"]], owners.get(kv[0]) != b, -kv[1])):
            if c <= left:  # whole lines first, then part of one more
                give(a, b, lid, c)
                left -= c
        if left:
            rest = [lid for lid in pool if alloc[a].get(lid, 0) >= left]
            if not rest:
                return
            give(a, b, min(rest, key=lambda lid: (rank[movable[lid]["section"]], alloc[a][lid])), left)


def compute(doc: dict[str, Any], sources: list[str] | None = None, method: str = "blocks",
            personal: dict[str, str] | None = None, blocks: dict[str, str] | None = None) -> dict[str, Any]:
    """The split. `sources`: income ids (None or empty: all). `personal`: {line id: source id, or "shared"} on top of
    the suggestions (not for blocks). `blocks`: {block key: "auto", "shared" or an income id} on top of the
    defaults (blocks only)."""
    if method not in METHODS:
        raise ValueError(f"How to split is one of {', '.join(METHODS)}.")
    every = {i["id"]: i for i in doc.get("income") or []}
    chosen = [every[s] for s in (sources or list(every)) if s in every and service.monthly(every[s]) > 0]
    if not chosen:
        raise ValueError("Choose at least one income source with an amount.")
    ids = [s["id"] for s in chosen]
    income = {s["id"]: service.monthly(s) for s in chosen}
    lines = _lines(doc)
    by_income = {i: income[i] / sum(income.values()) for i in ids}
    if method == "blocks":
        return _blocks(doc, every, ids, income, lines, by_income, blocks)
    pins = {**suggested_personal(doc, chosen), **(personal or {})}
    pins = {k: v for k, v in pins.items() if v in ids}  # "shared", or a source not in the split: shared
    total = sum(line["monthly"] for line in lines)
    weight = dict(by_income) if method != "equal" else {i: 1 / len(ids) for i in ids}
    target = {i: weight[i] * total for i in ids}
    alloc: dict[str, dict[str, float]] = {i: {} for i in ids}  # source -> line id -> monthly
    for line in lines:
        if line["id"] in pins:
            alloc[pins[line["id"]]][line["id"]] = line["monthly"]
    pinned = {i: sum(alloc[i].values()) for i in ids}
    shared = [line for line in lines if line["id"] not in pins]
    pool = sum(line["monthly"] for line in shared)
    need = {i: max(0.0, target[i] - pinned[i]) for i in ids}
    if sum(need.values()) <= 0:
        need = dict(weight)
    share = {i: need[i] / sum(need.values()) for i in ids}
    if method == "lines":
        left = {i: share[i] * pool for i in ids}
        for line in sorted(shared, key=lambda x: -x["monthly"]):
            who = max(ids, key=lambda i: (left[i], -ids.index(i)))
            alloc[who][line["id"]] = line["monthly"]
            left[who] -= line["monthly"]
    else:
        for line in shared:
            for i, cents in _cents({i: line["monthly"] * share[i] for i in ids}).items():
                alloc[i][line["id"]] = cents / 100
    return _result(method, every, ids, income, lines, alloc, set(pins), {
        "personal": {k: v for k, v in pins.items()}, "suggested": suggested_personal(doc, chosen)})


def _blocks(doc: dict[str, Any], every: dict[str, Any], ids: list[str], income: dict[str, float], lines: list[dict[str, Any]],
            weight: dict[str, float], blocks: dict[str, str] | None) -> dict[str, Any]:
    """Blocks (11.13): each block to one income, then (12.54) a line or so split between them, so everyone pays exactly
    the same share of their income; a shared block is split by income; a block given to an income stays with it whole."""
    all_blocks = blocks_of(doc)
    rules = {**default_rules(doc), **{k: v for k, v in (blocks or {}).items() if v in RULES or v in every}}
    rule = {b["key"]: (rules.get(b["key"], "auto") if rules.get(b["key"], "auto") in RULES or rules.get(b["key"]) in ids else "auto")
            for b in all_blocks}
    by_id = {line["id"]: line for line in lines}
    alloc: dict[str, dict[str, int]] = {i: {} for i in ids}  # income -> line id -> cents a month
    auto = [b for b in all_blocks if rule[b["key"]] == "auto"]
    pays_of = salaries([every[i] for i in ids])
    by_salary = {i: weight[i] / sum(weight[k] for k in pays_of) for i in pays_of}
    for b in all_blocks:
        if rule[b["key"]] == "auto":
            continue
        part = {rule[b["key"]]: 1.0} if rule[b["key"]] != "shared" else by_salary if _between_salaries(b) else weight
        for lid in b["lines"]:
            for i, cents in _cents({i: by_id[lid]["monthly"] * p for i, p in part.items()}).items():
                if cents:
                    alloc[i][lid] = cents
    fixed = {i: sum(alloc[i].values()) / 100 for i in ids}
    target = _targets(weight, fixed, sum(line["monthly"] for line in lines))
    for b, who in zip(auto, _assign([b["monthly"] for b in auto], {i: target[i] - fixed[i] for i in ids}, [b["key"] != "expenses" for b in auto])):
        for lid in b["lines"]:
            alloc[who][lid] = round(by_id[lid]["monthly"] * 100)
    movable = {lid: by_id[lid] for b in auto for lid in b["lines"]}
    _even_out(alloc, movable, _cents(target), suggested_personal(doc, [every[i] for i in ids]))
    block_out = []
    for b in all_blocks:
        pays = {i: sum(alloc[i].get(lid, 0) for lid in b["lines"]) for i in ids}
        block_out.append({"key": b["key"], "name": b["name"], "monthly": b["monthly"], "rule": rule[b["key"]],
                          "paid_by": [{"id": i, "name": every[i]["name"], "monthly": c / 100, "share": round(c / b["monthly"], 1)}
                                      for i, c in sorted(pays.items(), key=lambda kv: -kv[1] if rule[b["key"]] != "shared" else 0) if c],
                          **({"salaries": [{"id": i, "name": every[i]["name"]} for i in pays_of]} if _between_salaries(b) else {})})
    split_lines = [{"id": lid, "name": line["name"], "section": line["section"], "monthly": line["monthly"],
                    "paid_by": [{"id": i, "name": every[i]["name"], "monthly": alloc[i][lid] / 100,
                                 "per_pay": round(alloc[i][lid] / 100 / service.times_a_month(every[i]), 2)} for i in ids if alloc[i].get(lid)]}
                   for lid, line in movable.items() if sum(1 for i in ids if alloc[i].get(lid)) > 1]
    out = _result("blocks", every, ids, income, lines, {i: {lid: c / 100 for lid, c in mine.items()} for i, mine in alloc.items()}, set(),
                  {"personal": {}, "suggested": {}, "blocks": block_out, "rules": rule, "split_lines": split_lines})
    for s in out["sources"]:  # what each income pays, block by block; the lines too when it pays only some of a block
        s["blocks"] = [{"key": b["key"], "name": b["name"], "monthly": p["monthly"], "shared": len(b["paid_by"]) > 1, "share": p["share"],
                        "lines": [{"id": lid, "name": by_id[lid]["name"], "monthly": alloc[s["id"]][lid] / 100, "of": by_id[lid]["monthly"],
                                   "whole": alloc[s["id"]][lid] == round(by_id[lid]["monthly"] * 100)}
                                  for lid in raw["lines"] if alloc[s["id"]].get(lid)] if len(b["paid_by"]) > 1 and b["rule"] == "auto" and len(raw["lines"]) > 1 else []}
                       for b, raw in zip(block_out, all_blocks) for p in b["paid_by"] if p["id"] == s["id"]]
    return out


def _result(method: str, every: dict[str, Any], ids: list[str], income: dict[str, float], lines: list[dict[str, Any]],
            alloc: dict[str, dict[str, float]], pins: set[str], extra: dict[str, Any]) -> dict[str, Any]:
    total = sum(line["monthly"] for line in lines)
    by_id = {line["id"]: line for line in lines}
    out_sources = []
    for i in ids:
        src = every[i]
        mine = alloc[i]
        tot = round(sum(mine.values()), 2)
        per_pay = service.times_a_month(src)  # 12.54: exactly 2 a month when a month is 4 weeks
        out_sources.append({
            "id": i, "name": src["name"], "every": src.get("every") or "monthly", "income": round(income[i], 2),
            "total": tot, "per_pay": round(tot / per_pay, 2), "left": round(income[i] - tot, 2),
            "percent_of_income": round(tot / income[i] * 100, 1) if income[i] else None,
            "share_of_budget": round(tot / total * 100, 1) if total else 0.0,
            "share_of_income": round(income[i] / sum(income.values()) * 100, 1),
            "sections": {s: round(sum(v for k, v in mine.items() if by_id[k]["section"] == s), 2) for s in service.SECTIONS},
            "lines": [{"id": k, "name": by_id[k]["name"], "section": by_id[k]["section"], "monthly": round(v, 2),
                       "whole": abs(v - by_id[k]["monthly"]) < 0.01, "personal": k in pins}
                      for k, v in sorted(mine.items(), key=lambda kv: (service.SECTIONS.index(by_id[kv[0]]["section"]), -kv[1])) if v > 0],
        })
    left_out = [{"id": s["id"], "name": s["name"], "income": round(service.monthly(s), 2)} for s in every.values() if s["id"] not in ids]
    in_split = sum(income.values())
    return {
        "method": method, "sources": out_sources, "left_out": left_out, "total": round(total, 2),
        "income": round(in_split, 2), "short": round(max(0.0, total - in_split), 2),
        "lines": [{"id": line["id"], "name": line["name"], "section": line["section"], "monthly": line["monthly"]} for line in lines],
        "blocks": [], "split_lines": [], **extra,
    }


def _settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw or {}
    return {"sources": list(raw.get("sources") or []), "method": raw.get("method") if raw.get("method") in METHODS else "blocks",
            "personal": dict(raw.get("personal") or {}), "blocks": dict(raw.get("blocks") or {})}


def get() -> dict[str, Any]:
    """The saved split checked against today's budget: still right, or what changed and the split it would be now."""
    doc = service.get()
    saved = json_store.read(_path(), None)
    if not saved:
        try:
            return {"saved": None, "now": compute(doc), "stale": False, "changes": [], "settings": _settings(None)}
        except ValueError as exc:
            return {"saved": None, "now": None, "stale": False, "changes": [], "settings": _settings(None), "error": str(exc)}
    settings = _settings(saved.get("settings"))
    engine = saved.get("engine", 1) if settings["method"] == "blocks" else ENGINE
    older = engine < 2
    stale = older or saved.get("fingerprint") != fingerprint(doc)
    known = {i["id"] for i in doc.get("income") or []}
    settings["sources"] = [s for s in settings["sources"] if s in known]
    moved = False
    try:
        now = compute(doc, **settings) if stale or engine < ENGINE else saved.get("result")
        if not stale and engine < ENGINE:  # only said when it makes a difference to this split
            moved = stale = now["sources"] != (saved.get("result") or {}).get("sources")
        error = None
    except ValueError as exc:
        now, error = None, str(exc)
    return {"saved": {"made_at": saved.get("made_at"), "result": saved.get("result")}, "now": now, "stale": stale,
            "changes": [*changes(saved.get("snapshot") or {}, doc), *(["Splits now come out exact, with a line or so shared"] if older else []),
                        *(["Relocation is now split between the salaries only"] if moved else [])] if stale else [], "settings": settings, "error": error}


def save(sources: list[str] | None, method: str, personal: dict[str, str] | None, blocks: dict[str, str] | None = None) -> dict[str, Any]:
    doc = service.get()
    result = compute(doc, sources, method, personal, blocks)
    settings = {"sources": list(sources or []), "method": method, "personal": dict(personal or {}), "blocks": dict(blocks or {})}
    json_store.write(_path(), {"settings": settings, "engine": ENGINE, "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "fingerprint": fingerprint(doc), "snapshot": _snapshot(doc), "result": result})
    return get()
