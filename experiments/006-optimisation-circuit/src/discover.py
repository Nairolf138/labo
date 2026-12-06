"""Find shareable expressions in a nameless Boolean network."""

from collections import Counter, defaultdict
from functools import cache, reduce
from itertools import combinations, product
import random


# Adapter from Yosys primitives to truth tables, bit index a + 2*b.
TABLES = {"$_AND_": 8, "$_OR_": 14, "$_XOR_": 6, "$_XNOR_": 9,
          "$_NAND_": 7, "$_NOR_": 1, "$_ANDNOT_": 2, "$_ORNOT_": 11}


def evaluate(table, a, b):
    return table >> (a + 2*b) & 1


def laws(table):
    op = lambda a, b: evaluate(table, a, b)
    if any(op(a, b) != op(b, a) or op(op(a, b), c) != op(a, op(b, c))
           for a, b, c in product(range(2), repeat=3)):
        return None
    for identity in (0, 1):
        if all(op(identity, x) == x for x in (0, 1)):
            return identity, all(op(x, x) == identity for x in (0, 1))
    return None


def extract(module):
    """Only numeric connectivity and truth tables reach the factor search."""
    graph = {}
    consumers = defaultdict(set)
    protected = {bit for port in module["ports"].values() if port["direction"] == "output"
                 for bit in port["bits"]}
    for cell in module["cells"].values():
        ports = cell["connections"]
        table = TABLES.get(cell["type"])
        if table is not None and laws(table) and all(isinstance(ports[p][0], int) for p in "AB"):
            out = ports["Y"][0]
            args = (ports["A"][0], ports["B"][0])
            graph[out] = table, args
            for bit in args:
                consumers[bit].add(table)
        else:
            for bits in ports.values():
                protected.update(bits)

    @cache
    def support(bit, table):
        if bit not in graph or graph[bit][0] != table:
            return frozenset([bit])
        a, b = graph[bit][1]
        left, right = support(a, table), support(b, table)
        return left ^ right if laws(table)[1] else left | right

    families = defaultdict(dict)
    for bit, (table, _) in sorted(graph.items()):
        if bit in protected or consumers[bit] - {table}:
            families[table][bit] = support(bit, table)
    return families


def lut_count(terms):
    return (max(0, terms - 1) + 2) // 3


def factor(rows, width, rng, allocate):
    """Greedy pair CSE, or CSE scored by the number of four-input LUTs saved."""
    groups = {}
    changed = set()
    while True:
        counts = defaultdict(list)
        for out, terms in sorted(rows.items()):
            ordered = sorted(terms)
            for size in range(2, min(len(terms), width) + 1):
                for group in combinations(ordered, size):
                    counts[group].append(out)
        best = None
        ties = []
        for group, users in sorted(counts.items()):
            if len(users) < 2:
                continue
            k = len(group)
            if width == 2:
                score = (len(users),)
            else:
                gain = sum(lut_count(len(rows[u])) - lut_count(len(rows[u]) - k + 1)
                           for u in users) - 1
                if gain < 0:
                    continue
                score = (gain, (k - 1) * (len(users) - 1))
            if best is None or score > best:
                best, ties = score, [group]
            elif score == best:
                ties.append(group)
        if not ties:
            return groups, changed
        group = rng.choice(ties)
        wire = allocate()
        users = counts[group]
        groups[wire] = (group, tuple(users))
        for out in users:
            rows[out] = rows[out].difference(group) | {wire}
        changed.update(users)


def lut(table, args, out):
    size = len(args)
    mask = 0
    for pattern in range(1 << size):
        bits = [(pattern >> i) & 1 for i in range(size)]
        mask |= reduce(lambda a, b: evaluate(table, a, b), bits) << pattern
    return {"type": "$lut", "hide_name": 1, "attributes": {},
            "parameters": {"WIDTH": format(size, "032b"), "LUT": format(mask, f"0{1 << size}b")},
            "port_directions": {"A": "input", "Y": "output"},
            "connections": {"A": list(args), "Y": [out]}}


def rewrite(module, width, seed):
    families = extract(module)
    cells = module["cells"]
    drivers = {c["connections"]["Y"][0]: name for name, c in cells.items()
               if "Y" in c["connections"]}
    existing = [bit for c in cells.values() for bits in c["connections"].values()
                for bit in bits if isinstance(bit, int)]
    next_wire = max(existing) + 1

    def allocate():
        nonlocal next_wire
        bit = next_wire
        next_wire += 1
        return bit

    depth = Counter()

    def emit(table, args, out):
        cells[f"$discovered_{out}"] = lut(table, args, out)
        depth[out] = 1 + max(depth[bit] for bit in args)

    rng = random.Random(seed)
    trace = []
    for table, rows in sorted(families.items()):
        original = dict(rows)
        groups, changed = factor(rows, width, rng, allocate)
        if not changed:
            continue
        for bit, (args, _) in groups.items():
            emit(table, args, bit)
        for out in sorted(changed):
            del cells[drivers[out]]
            terms = list(rows[out])
            while len(terms) > 4:
                terms.sort(key=lambda t: (depth[t], t))
                size = (len(terms) - 2) % 3 + 2
                temp = allocate()
                emit(table, terms[:size], temp)
                terms = terms[size:] + [temp]
            emit(table, sorted(terms), out)
        trace.append({"table": table, "roots_examined": len(rows),
                      "roots_changed": sorted(changed),
                      "groups": [{"wire": bit, "inputs": args, "users": users}
                                 for bit, (args, users) in groups.items()],
                      "original_supports": {str(bit): sorted(original[bit]) for bit in sorted(changed)}})
    return trace
