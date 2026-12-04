"""Search for an equivalence certificate using Glucose and annotate its RUP steps."""
import argparse
from collections import defaultdict, deque
import json
from pathlib import Path

from pysat.solvers import Glucose4
import wasmtime as wasm

from bit_cnf import disagreement
from check_certificate import MAX_BYTES, header, verify
from wasm32 import WasmProgram, atomic_write


class Propagation:
    """Discover hints using two watched literals per non-unit clause."""
    def __init__(self, clauses):
        self.clauses = [None]
        self.watch = defaultdict(list)
        self.units = []
        self.empty = None
        for clause in clauses:
            self.add(clause)

    def add(self, clause):
        clause = list(clause)
        index = len(self.clauses)
        self.clauses.append(clause)
        if len(clause) > 1:
            for literal in clause[:2]:
                self.watch[literal].append(index)
        elif clause:
            self.units.append((clause[0], index))
        else:
            self.empty = index

    def explain(self, reasons, conflict):
        # Trace the conflict back through only the assignments it needs.
        needed = {-lit for lit in self.clauses[conflict]}
        retained = [conflict]
        for lit, index in reversed(reasons):
            if lit in needed:
                retained.append(index)
                needed.update(-other for other in self.clauses[index] if other != lit)
        return list(reversed(retained))

    def hints(self, lemma):
        if self.empty:
            return [self.empty]
        assigned = {-lit for lit in lemma}
        pending = deque(assigned)
        reasons = []
        for lit, index in self.units:
            if lit in assigned:
                continue
            if -lit in assigned:
                return self.explain(reasons, index)
            reasons.append((lit, index))
            assigned.add(lit)
            pending.append(lit)
        while pending:
            false_literal = -pending.popleft()
            watchers = self.watch[false_literal]
            i = 0
            while i < len(watchers):
                index = watchers[i]
                clause = self.clauses[index]
                if clause[0] == false_literal:
                    clause[0], clause[1] = clause[1], clause[0]
                other = clause[0]
                if other in assigned:
                    i += 1
                    continue
                replacement = next((j for j in range(2, len(clause)) if -clause[j] not in assigned), None)
                if replacement is not None:
                    clause[1], clause[replacement] = clause[replacement], clause[1]
                    watchers[i] = watchers[-1]
                    watchers.pop()
                    self.watch[clause[1]].append(index)
                    continue
                if -other in assigned:
                    return self.explain(reasons, index)
                reasons.append((other, index))
                assigned.add(other)
                pending.append(other)
                i += 1
        raise ValueError("solver trace contains an addition that is not RUP")


def certificate_bytes(reference, candidate, clauses, trace):
    propagation = Propagation(clauses)
    steps = []
    for line in trace:
        if line.startswith("d "):
            continue  # Retaining previously proved clauses preserves validity.
        numbers = list(map(int, line.split()))
        if not numbers or numbers[-1] != 0:
            raise ValueError("invalid proof trace")
        lemma = numbers[:-1]
        steps.append((lemma, propagation.hints(lemma)))
        if not lemma:
            break
        propagation.add(lemma)
    else:
        # Some solvers report a root contradiction without logging an empty clause.
        steps.append(([], propagation.hints([])))

    # Remove lemmas that the final conflict does not depend on.
    root_count = len(clauses)
    needed = {root_count + len(steps)}
    numbered = list(enumerate(steps, start=root_count + 1))
    for index, (_, hints) in reversed(numbered):
        if index in needed:
            needed.update(hints)
    encoded = bytearray()

    def write(row):
        encoded.extend((json.dumps(row, separators=(",", ":")) + "\n").encode())
        if len(encoded) > MAX_BYTES:
            raise ValueError("certificate exceeds 16 MiB")

    write(header(reference, candidate))
    translated = {}
    for index, (lemma, hints) in numbered:
        if index in needed:
            write([lemma, [hint if hint <= root_count else translated[hint] for hint in hints]])
            translated[index] = root_count + len(translated) + 1
    return bytes(encoded)


def prove(reference, candidate, conflicts):
    _, clauses = disagreement(reference, candidate)
    with Glucose4(bootstrap_with=clauses, with_proof=True) as solver:
        solver.conf_budget(conflicts)
        result = solver.solve_limited()
        if result is None:
            return None, {"status": "inconclusive"}
        if result:
            model = {lit for lit in solver.get_model() if lit > 0}
            x, y = [sum((start + i in model) << i for i in range(32)) for start in (2, 34)]
            expected, actual = reference.run(x, y), candidate.run(x, y)
            if actual == expected:
                raise RuntimeError("SAT witness disagrees with Wasmtime")
            return None, {"status": "different", "witness": {
                "x": x, "y": y, "reference": expected, "candidate": actual,
            }}
        data = certificate_bytes(reference, candidate, clauses, solver.get_proof() or [])
    return data, verify(reference, candidate, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--conflicts", type=int, default=20000)
    args = parser.parse_args()
    if not 1 <= args.conflicts <= 2147483647:
        parser.error("conflicts must be in [1, 2147483647]")
    try:
        if any(args.out.resolve() == p.resolve() for p in (args.reference, args.candidate)):
            raise ValueError("output must be distinct from both inputs")
        reference, candidate = [WasmProgram.load(p) for p in (args.reference, args.candidate)]
        data, report = prove(reference, candidate, args.conflicts)
        if data is not None:
            atomic_write(args.out, data)
    except (OSError, wasm.WasmtimeError, ValueError, RuntimeError) as error:
        report = {"status": "error", "reason": str(error)}
    print(json.dumps(report))
    return {"verified": 0, "different": 1}.get(report["status"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
