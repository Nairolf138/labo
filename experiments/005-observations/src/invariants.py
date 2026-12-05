"""Discover local conserved quantities from pairs of binary observations."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations


def templates(degree):
    """Monomials anchored in the first of two adjacent two-channel cells."""
    if not 1 <= degree <= 3:
        raise ValueError("supported degrees are 1 to 3")
    return tuple(
        term for size in range(1, degree + 1)
        for term in combinations(range(4), size) if term[0] < 2
    )


def instances(term, cells, anchor):
    return tuple((2 * anchor + channel) % (2 * cells) for channel in term)


def mask_for(wires):
    return sum(1 << wire for wire in wires)


def active(state, wires):
    return all(state >> wire & 1 for wire in wires)


def features(state, cells, terms):
    """One bit for the parity of occurrences of each template."""
    vector = 0
    for bit, term in enumerate(terms):
        occurrences = sum(active(state, instances(term, cells, anchor)) for anchor in range(cells))
        vector |= (occurrences & 1) << bit
    return vector


def kernel_basis(rows, width):
    """Nullspace of a matrix over F2, one packed vector per free variable."""
    pivots = {}
    for row in rows:
        while row:
            pivot = row.bit_length() - 1
            if pivot not in pivots:
                pivots[pivot] = row
                break
            row ^= pivots[pivot]
    basis = []
    for free in sorted(set(range(width)) - pivots.keys()):
        vector = 1 << free
        for pivot, row in sorted(pivots.items()):
            if (row & vector).bit_count() & 1:
                vector |= 1 << pivot
        basis.append(vector)
    return basis


@dataclass(frozen=True)
class Law:
    terms: tuple

    def value(self, state, cells):
        return features(state, cells, self.terms).bit_count() & 1

    def export(self):
        return {"format": "adjacent-bit-law-v1", "terms": self.terms}

    @classmethod
    def load(cls, data):
        if data.get("format") != "adjacent-bit-law-v1":
            raise ValueError("unsupported law representation")
        terms = tuple(tuple(term) for term in data["terms"])
        if (not terms or len(set(terms)) != len(terms)
                or any(any(type(slot) is not int for slot in term) or term not in templates(3) for term in terms)):
            raise ValueError("invalid law terms")
        return cls(terms)


def observation_space(observations, degree=3):
    terms = templates(degree)
    samples = [(features(a, n, terms), features(b, n, terms)) for n, a, b in observations]
    if not samples:
        raise ValueError("at least one transition is required")
    candidates = kernel_basis((a ^ b for a, b in samples), len(terms))
    return terms, samples, candidates


def law_for(terms, vector):
    return Law(tuple(term for i, term in enumerate(terms) if vector >> i & 1))


def discover(observations, degree=3):
    """Use only the before/after observations and sizes, with no move descriptions."""
    terms, samples, candidates = observation_space(observations, degree)
    diagnostics = {"candidateDimension": len(candidates), "observations": len(samples)}
    if len(candidates) != 1:
        return None, diagnostics
    vector = candidates[0]
    if len({(a & vector).bit_count() & 1 for a, _ in samples}) != 2:
        return None, diagnostics
    return law_for(terms, vector), diagnostics


@dataclass(frozen=True)
class Move:
    name: str
    wires: tuple
    table: tuple

    def __post_init__(self):
        if not self.wires or any(type(wire) is not int or wire < 0 for wire in self.wires):
            raise ValueError("local moves require nonnegative wire indices")
        if len(set(self.wires)) != len(self.wires) or len(self.wires) > 16:
            raise ValueError("local moves require at most sixteen distinct wires")
        if len(self.table) != 1 << len(self.wires):
            raise ValueError("incorrect local table size")
        if any(type(value) is not int or not 0 <= value < len(self.table) for value in self.table):
            raise ValueError("invalid local table output")

    def apply(self, state):
        row = sum(((state >> wire) & 1) << i for i, wire in enumerate(self.wires))
        changes = row ^ self.table[row]
        return state ^ mask_for(wire for i, wire in enumerate(self.wires) if changes >> i & 1)


def local_scope(law, touched, cells):
    if cells < 2 or any(not 0 <= wire < 2 * cells for wire in touched):
        raise ValueError("wire outside device")
    anchors = sorted({(wire // 2 + offset) % cells for wire in touched for offset in (-1, 0)})
    touched = set(touched)
    affected = [
        wires for term in law.terms for anchor in anchors
        if touched.intersection(wires := instances(term, cells, anchor))
    ]
    scope = sorted(touched.union(*(set(wires) for wires in affected)))
    return scope, affected


def check_local(law, move, cells):
    """Prove conservation or produce one concrete transition that refutes it."""
    scope, affected = local_scope(law, move.wires, cells)
    if len(scope) > 20:
        raise ValueError("local proof scope exceeded")
    positions = {wire: i for i, wire in enumerate(scope)}
    variable_masks = [mask_for(positions[wire] for wire in wires) for wires in affected]
    local_move = Move(move.name, tuple(positions[w] for w in move.wires), move.table)
    for assignment in range(1 << len(scope)):
        after = local_move.apply(assignment)
        delta = sum((assignment & mask == mask) != (after & mask == mask) for mask in variable_masks)
        if delta & 1:
            state = mask_for(wire for i, wire in enumerate(scope) if assignment >> i & 1)
            return {"status": "violated", "checked": assignment + 1,
                    "before": state, "after": move.apply(state), "scope": len(scope)}
    return {"status": "holds", "checked": 1 << len(scope), "scope": len(scope)}


def certify(law, moves, cells):
    checks = count = 0
    for move in moves:
        count += 1
        result = check_local(law, move, cells)
        checks += result["checked"]
        if result["status"] == "violated":
            return {**result, "move": move.name, "moves": count, "localAssignments": checks}
    return {"status": "holds", "moves": count, "localAssignments": checks}


def refine_space(terms, basis, moves, cells):
    """Keep the subspace that survives all moves, using exact counterexamples."""
    moves = tuple(moves)
    basis = list(basis)
    counterexamples = []
    while basis:
        for vector in basis:
            result = certify(law_for(terms, vector), moves, cells)
            if result["status"] == "violated":
                break
        else:
            return basis, counterexamples
        delta = features(result["before"], cells, terms) ^ features(result["after"], cells, terms)
        # Intersect the current space with the single equation law(delta) = 0.
        projected = sum(((candidate & delta).bit_count() & 1) << i for i, candidate in enumerate(basis))
        if projected == 0:
            raise RuntimeError("counterexample does not restrict the candidate space")
        pivot = projected.bit_length() - 1
        basis = [candidate ^ basis[pivot] if projected >> i & 1 else candidate
                 for i, candidate in enumerate(basis) if i != pivot]
        counterexamples.append(result)
    return basis, counterexamples


def complete_reversible(law, desired, cells, auxiliary, initialized=None):
    """Find a bijective gate preserving the law and the requested output ports.

    Auxiliary wires can change. If an initial pattern is supplied, the request
    is imposed only on inputs with that pattern, while the gate is globally
    bijective and conserves the law everywhere.
    """
    touched = (*desired.wires, *auxiliary)
    if len(set(touched)) != len(touched):
        raise ValueError("requested and auxiliary wires must be distinct")
    if initialized is not None and (type(initialized) is not int or not 0 <= initialized < 1 << len(auxiliary)):
        raise ValueError("invalid auxiliary initial pattern")
    scope, affected = local_scope(law, touched, cells)
    if len(scope) > 16:
        raise ValueError("local synthesis scope exceeded")

    positions = {wire: i for i, wire in enumerate(scope)}
    reserved = mask_for(positions[wire] for wire in set(scope) - set(touched))
    data = tuple(positions[w] for w in desired.wires)
    scratch = tuple(positions[w] for w in auxiliary)
    data_mask = mask_for(data)
    local_masks = [mask_for(positions[wire] for wire in term) for term in affected]
    local_desired = Move(desired.name, data, desired.table)

    def partition(state):
        signature = sum(state & mask == mask for mask in local_masks) & 1
        return state & reserved, signature

    available = defaultdict(list)
    required = defaultdict(list)
    free = defaultdict(list)
    for state in range(1 << len(scope)):
        context = partition(state)
        available[context, state & data_mask].append(state)
        aux = sum(((state >> wire) & 1) << index for index, wire in enumerate(scratch))
        if initialized is None or aux == initialized:
            required[context, local_desired.apply(state) & data_mask].append(state)
        else:
            free[context].append(state)

    table = [None] * (1 << len(scope))
    for key, sources in required.items():
        targets = available[key]
        if len(targets) < len(sources):
            (context, signature), requested = key
            return None, {"status": "impossible", "localWires": scope, "unchangedContext": context,
                          "signature": signature, "requestedData": requested,
                          "sourceCount": len(sources), "targetCount": len(targets)}
        for a, b in zip(sources, targets):
            table[a] = b
        del targets[:len(sources)]

    remaining = defaultdict(list)
    for (context, _), states in available.items():
        remaining[context].extend(states)
    for context, sources in free.items():
        for a, b in zip(sources, remaining[context], strict=True):
            table[a] = b
    return Move("completed_" + desired.name, tuple(scope), tuple(table)), {
        "status": "synthesized", "localWires": scope, "localRows": len(table),
        "requestedRows": sum(map(len, required.values())),
    }
