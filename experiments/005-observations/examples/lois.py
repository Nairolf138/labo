"""Discovery, blind transfer and falsification of a conserved quantity."""
import argparse
from collections import Counter, deque
from hashlib import sha256
from itertools import combinations, permutations
import json
from pathlib import Path
from random import Random
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from invariants import (
    Law, Move, certify, complete_reversible, discover, law_for, observation_space, refine_space,
)


def gate(name, wires, operation):
    table = []
    for index in range(1 << len(wires)):
        bits = tuple(index >> i & 1 for i in range(len(wires)))
        table.append(sum(bit << i for i, bit in enumerate(operation(*bits))))
    return Move(name, tuple(wires), tuple(table))


def training_instrument(cells):
    for i in range(cells):
        a, b = 2 * i, 2 * i + 1
        c, d = (b + 1) % (2 * cells), (b + 2) % (2 * cells)
        yield gate(f"transpose_{i}", (a, b), lambda x, y: (y, x))
        yield gate(f"guarded_{i}", (a, b), lambda x, y: (x ^ (1 ^ y), y))
        yield gate(f"dual_add_{i}", (a, b, c, d), lambda w, x, y, z: (w ^ y, x, y, z ^ x))


def transfer_instrument(cells):
    for i in range(cells):
        j = (i + 17) % cells
        # The two device versions have disjoint local transition tables.
        wires = (2 * i, 2 * i + 1, 2 * j, 2 * j + 1)
        yield gate(f"exchange_{i}", wires, lambda a, b, c, d: (c, d, a, b))
        yield Move(f"conditional_complement_{i}", wires,
                   tuple(row ^ 15 if row.bit_count() % 2 == 0 else row for row in range(16)))


def observations(seed):
    rng = Random(seed)
    for cells in (3, 5):
        device = tuple(training_instrument(cells))
        for _ in range(64):
            before = rng.getrandbits(2 * cells)
            yield cells, before, rng.choice(device).apply(before)


def component_sizes(law, device=None):
    cells = 4
    if device is None:
        device = tuple(transfer_instrument(cells))
    unseen = set(range(1 << (2 * cells)))
    components = []
    while unseen:
        start = min(unseen)
        found = {start}
        queue = deque([start])
        while queue:
            state = queue.popleft()
            for move in device:
                after = move.apply(state)
                if after not in found:
                    found.add(after)
                    queue.append(after)
        unseen.difference_update(found)
        assert len({law.value(state, cells) for state in found}) == 1
        components.append(len(found))
    basin = Counter(law.value(state, cells) for state in range(1 << (2 * cells)))
    return {"states": sum(components), "components": len(components),
            "sectors": len(basin), "unreachablePairs": sum(components) ** 2 - sum(n * n for n in components),
            "unreachablePairsExcluded": sum(components) ** 2 - sum(n * n for n in basin.values())}


def gate_catalogue(law):
    results = Counter()
    for order in permutations(range(4)):
        move = Move("catalogue", (0, 1), order)
        test = certify(law, [move], 2)
        results[test["status"]] += 1
    return dict(results)


def search_routes(allowed, prepared):
    initial = tuple((prepared << 2) | datum for datum in range(4))
    paths = {initial: ()}
    queue = deque([initial])
    routes = {}
    while queue and len(routes) < 24:
        states = queue.popleft()
        logical = tuple(state & 3 for state in states)
        if len(set(logical)) == 4:
            routes.setdefault(logical, paths[states])
        for move in allowed:
            next_states = tuple(move.apply(state) for state in states)
            if next_states not in paths:
                paths[next_states] = (*paths[states], move.name)
                queue.append(next_states)
    return initial, paths, routes


def route_on_other_instrument(law, offered=None, prepared=0):
    # The receiver offers local truth tables independently of the training
    # instrument. The frozen law decides which it is allowed to use.
    cells = 2
    if offered is None:
        offered = [
            Move(f"cell{cell}_table{index:02}", (2 * cell, 2 * cell + 1), order)
            for cell in range(cells) for index, order in enumerate(permutations(range(4)))
        ]
        offered.extend(transfer_instrument(cells))
    allowed = [action for action in offered if certify(law, [action], cells)["status"] == "holds"]
    initial, paths, routes = search_routes(allowed, prepared)

    by_name = {move.name: move for move in allowed}
    programs = []
    for requested, path in sorted(routes.items()):
        outputs = initial
        for action in path:
            outputs = tuple(by_name[action].apply(state) for state in outputs)
        assert tuple(state & 3 for state in outputs) == requested
        assert all(law.value(a, cells) == law.value(b, cells) for a, b in zip(initial, outputs))
        programs.append({"function": requested, "inputs": initial, "outputs": outputs, "program": path})

    # For the same logical functions without a promised auxiliary state,
    # check existence of any reversible completion, even one outside the library.
    unprepared = sum(
        complete_reversible(law, Move("logical", (0, 1), order), cells, (2, 3))[0] is not None
        for order in permutations(range(4))
    )
    return {"offered": len(offered), "usedCatalogue": len(allowed), "tuplesExplored": len(paths),
            "withoutInitialization": unprepared, "withInitialization": len(routes),
            "longestShortestProgram": max(map(len, routes.values()), default=0), "programs": programs}


def design_new_operation(law):
    # The request, withheld until after discovery: flip wire 0, while keeping
    # all other data wires. Two spare wires are available at the far end.
    cells = 64
    flip = Move("requested_flip", (0,), (1, 0))
    auxiliary = (126, 127)
    gate, unprepared = complete_reversible(law, flip, cells, auxiliary)
    assert gate is None
    gate, prepared = complete_reversible(law, flip, cells, auxiliary, initialized=0)
    assert gate is not None
    assert len(set(gate.table)) == len(gate.table)
    proof = certify(law, [gate], cells)
    assert proof["status"] == "holds"

    # Independently replay the requested behavior on every data-cell input.
    for before in range(4):
        after = gate.apply(before)
        assert after & 3 == before ^ 1
        assert after & ((1 << 126) - 1) == before ^ 1
    return {"without_initialization": unprepared,
            "initialized": {**prepared, "verifiedAssignments": proof["localAssignments"],
                            "table": gate.table}}


def design_one_extra_action(law, existing):
    """Find the most useful single table edit among all reversible transpositions."""
    initial, _, original = search_routes(existing, prepared=0)
    best = None
    best_routes = original
    candidates = 0
    gains = Counter()
    for first, second in combinations(range(16), 2):
        table = list(range(16))
        table[first], table[second] = table[second], table[first]
        action = Move("new_action", (0, 1, 2, 3), tuple(table))
        if certify(law, [action], 2)["status"] != "holds":
            continue
        candidates += 1
        _, _, routes = search_routes([*existing, action], prepared=0)
        gains[len(routes)] += 1
        if len(routes) > len(best_routes):
            best, best_routes = action, routes
    report = {"certifiedCandidates": candidates, "originalFunctions": len(original),
              "functionsWithOneNewAction": len(best_routes), "candidateOutcomes": dict(sorted(gains.items()))}
    if best is not None:
        added = sorted(best_routes.keys() - original.keys())[0]
        path = best_routes[added]
        catalogue = {move.name: move for move in [*existing, best]}
        states = initial
        for name in path:
            states = tuple(catalogue[name].apply(state) for state in states)
        assert tuple(state & 3 for state in states) == added
        assert all(law.value(a, 2) == law.value(b, 2) for a, b in zip(initial, states))
        report.update(table=best.table, newFunction=added, program=path)
    return report


def resampling_control():
    """Train and transfer on random gate libraries picked without a target law."""
    def instrument(swaps, cells):
        for index, (first, second) in enumerate(swaps):
            table = list(range(16))
            table[first], table[second] = table[second], table[first]
            for i in range(cells):
                j = (i + 1) % cells
                yield Move(f"swapped_rows_{index}_at_{i}", (2 * i, 2 * i + 1, 2 * j, 2 * j + 1), tuple(table))

    rng = Random(838)
    choices = tuple(combinations(range(16), 2))
    outcome = Counter()
    laws = Counter()
    uses = []
    space_results = Counter()
    improved_uses = []
    for trial in range(96):
        selected = rng.sample(choices, 6)
        samples = []
        for cells in (3, 5):
            gates = tuple(instrument(selected[:3], cells))
            for _ in range(96):
                before = rng.getrandbits(2 * cells)
                samples.append((cells, before, rng.choice(gates).apply(before)))
        sender = tuple(instrument(selected[:3], 17))
        recipient = tuple(instrument(selected[3:], 17))
        law, _ = discover(samples)
        if law is None:
            outcome["abstained"] += 1
        elif certify(law, sender, 17)["status"] != "holds":
            outcome["spurious"] += 1
        elif certify(law, recipient, 17)["status"] != "holds":
            outcome["did_not_transfer"] += 1
        else:
            outcome["transferred"] += 1
            laws[law.terms] += 1
            frozen = Law.load(json.loads(json.dumps(law.export())))
            receiver = list(instrument(selected[3:], 2))
            attempts = [route_on_other_instrument(frozen, receiver, prepared) for prepared in range(4)]
            uses.append({"trial": trial + 1, "terms": frozen.terms, "canonical": attempts[0],
                         "functionsByAuxiliaryState": [item["withInitialization"] for item in attempts]})

        terms, _, proposed = observation_space(samples)
        reference, sender_conflicts = refine_space(terms, proposed, sender, 17)
        shared, receiver_conflicts = refine_space(terms, reference, recipient, 17)
        if shared:
            space_results["nonzero_shared"] += 1
            recovered = law_for(terms, shared[0])
            receiver = list(instrument(selected[3:], 2))
            routes = route_on_other_instrument(recovered, receiver)
            improved_uses.append({"trial": trial + 1, "terms": recovered.terms,
                                  "senderDimension": len(reference), "sharedDimension": len(shared),
                                  "counterexamples": len(sender_conflicts) + len(receiver_conflicts),
                                  "routedOperations": routes["withInitialization"],
                                  "design": design_one_extra_action(recovered, receiver),
                                  "reachability": component_sizes(recovered, tuple(instrument(selected[3:], 4)))})
        else:
            space_results["zero_shared"] += 1
    return {"draws": 96, "outcomes": dict(outcome), "uses": uses,
            "spaceOutcomes": dict(space_results), "spaceUses": improved_uses,
            "laws": [{"terms": terms, "transfers": count} for terms, count in sorted(laws.items())]}


def learn_artifact(seed):
    samples = list(observations(seed))
    linear, linear_report = discover(samples, degree=1)
    law, learned = discover(samples)
    if law is None or linear is not None:
        raise RuntimeError("failed to isolate a unique nonlinear law")
    artifact = (json.dumps(law.export(), separators=(",", ":"), sort_keys=True) + "\n").encode()
    return artifact, {"discovery": learned, "without_products": linear_report}


def use_artifact(artifact):
    # This receiver sees only the serialized discovery and the port convention.
    law = Law.load(json.loads(artifact))
    report = {"lawSha256": sha256(artifact).hexdigest(), **law.export()}
    cells = 4096
    start = perf_counter()
    transfer = certify(law, transfer_instrument(cells), cells)
    report["transfer"] = {**transfer, "cells": cells, "binaryInputs": 2 * cells,
                          "milliseconds": round((perf_counter() - start) * 1000, 1)}
    assert transfer["status"] == "holds"

    rng = Random(64521)
    rejections = 0
    for _ in range(64):
        before, candidate = [rng.getrandbits(2 * cells) for _ in range(2)]
        rejections += law.value(before, cells) != law.value(candidate, cells)
    report["unseen_goals"] = {"pairs": 64, "proved_unreachable": rejections}
    report["small_exact_control"] = component_sizes(law)
    report["independent_gate_catalogue"] = gate_catalogue(law)
    report["new_operation"] = design_new_operation(law)
    report["routed_operation"] = route_on_other_instrument(law)

    # Break the law at one local configuration outside the discovery process.
    table = list(range(1 << 12))
    table[-1] ^= 1
    rare = Move("rare_one_bit_change", tuple(range(12)), tuple(table))
    rng = Random(144)
    states = [rng.getrandbits(128) for _ in range(512)]
    randomized_violations = sum(law.value(s, 64) != law.value(rare.apply(s), 64) for s in states)
    violation = certify(law, [rare], 64)
    assert violation["status"] == "violated"
    assert law.value(violation["before"], 64) != law.value(violation["after"], 64)
    report["negative_control"] = {**violation, "randomTrials": 512,
                                  "randomViolations": randomized_violations}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--learn-only", action="store_true")
    modes.add_argument("--use-law", type=Path, help="verify and reuse this artifact without training")
    parser.add_argument("--seed", type=int, default=137)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--random-control", action="store_true")
    args = parser.parse_args()
    if args.use_law:
        artifact = args.use_law.read_bytes()
        report = use_artifact(artifact)
    else:
        artifact, report = learn_artifact(args.seed)
        if not args.learn_only:
            report.update(use_artifact(artifact))
    if args.random_control:
        report["random_control"] = resampling_control()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        if not args.use_law:
            (args.out / "loi.json").write_bytes(artifact)
        (args.out / "resultats.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))




if __name__ == "__main__":
    main()
