"""Rebuild a Relai disagreement formula and check the supplied RUP hints."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import wasmtime as wasm

from bit_cnf import disagreement
from wasm32 import WasmProgram

MAX_BYTES = 16 * 1024 * 1024


def header(reference, candidate):
    return {"format": "relai-rup-v1", "referenceSha256": reference.digest, "candidateSha256": candidate.digest}


def check_steps(variable_count, original, steps):
    """A proved clause is implied by all earlier clauses under unit propagation."""
    clauses = [None, *original]  # 1-based clause IDs
    proved_empty = False
    for clause, hints in steps:
        if proved_empty:
            raise ValueError("steps after the empty clause")
        if not isinstance(clause, list) or not all(
            type(lit) is int and 0 < abs(lit) <= variable_count for lit in clause
        ):
            raise ValueError("invalid lemma literals")
        if len({abs(lit) for lit in clause}) != len(clause):
            raise ValueError("repeated lemma variable")
        if not isinstance(hints, list) or not hints:
            raise ValueError("missing propagation hints")

        assigned = {-lit for lit in clause}
        for index, hint in enumerate(hints):
            if type(hint) is not int or not 1 <= hint < len(clauses):
                raise ValueError("hint references an unavailable clause")
            unit = None
            for lit in clauses[hint]:
                if lit in assigned:
                    raise ValueError("hint is already satisfied")
                if -lit not in assigned:
                    if unit is not None:
                        raise ValueError("hint is not unit or contradictory")
                    unit = lit
            if (unit is None) != (index == len(hints) - 1):
                raise ValueError("propagation must end with a conflict")
            if unit is not None:
                assigned.add(unit)
        clauses.append(clause)
        proved_empty = not clause
    if not proved_empty:
        raise ValueError("certificate ends without the empty clause")


def verify(reference, candidate, certificate):
    if len(certificate) > MAX_BYTES:
        raise ValueError("certificate exceeds 16 MiB")
    rows = BytesIO(certificate)
    if json.loads(rows.readline()) != header(reference, candidate):
        raise ValueError("certificate does not match these binaries or this format")
    count, clauses = disagreement(reference, candidate)
    check_steps(count, clauses, (json.loads(row) for row in rows))
    return {"status": "verified", **header(reference, candidate), "certificateSha256": sha256(certificate).hexdigest(),
            "bytes": len(certificate), "variables": count, "clauses": len(clauses)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("certificate", type=Path)
    args = parser.parse_args()
    try:
        # A local reference is required. The certificate never supplies its own reference.
        reference, candidate = [WasmProgram.load(path) for path in (args.reference, args.candidate)]
        with args.certificate.open("rb") as stream:
            report = verify(reference, candidate, stream.read(MAX_BYTES + 1))
    except (OSError, wasm.WasmtimeError, ValueError, TypeError, RecursionError) as error:
        print(json.dumps({"status": "rejected", "reason": str(error)}))
        return 2
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
