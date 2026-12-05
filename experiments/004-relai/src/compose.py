"""Verify component replacements and link a locally approved Relai graph."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

import wasmtime as wasm

from bit_cnf import Circuit
from check_certificate import MAX_BYTES, verify
from wasm32 import ENGINE, WasmProgram, atomic_write, interpret, uleb


@dataclass(frozen=True)
class Pipeline:
    arity: int
    steps: tuple
    result: int


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,47}", value)


def unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key {key}")
        result[key] = value
    return result


def parse_plan(data):
    plan = json.loads(data, object_pairs_hook=unique_keys)
    if not isinstance(plan, dict) or set(plan) != {"version", "pipelines"}:
        raise ValueError("expected a version 1 composition plan")
    if type(plan["version"]) is not int or plan["version"] != 1:
        raise ValueError("unsupported composition plan version")
    pipelines = plan["pipelines"]
    if not isinstance(pipelines, dict) or not 1 <= len(pipelines) <= 64:
        raise ValueError("expected 1 to 64 exported pipelines")
    output = {}
    for name, spec in pipelines.items():
        if not identifier(name) or not isinstance(spec, dict) or set(spec) != {"inputs", "steps", "result"}:
            raise ValueError(f"invalid pipeline {name!r}")
        arity, steps, result = spec["inputs"], spec["steps"], spec["result"]
        if type(arity) is not int or not 1 <= arity <= 32 or not isinstance(steps, list) or len(steps) > 256:
            raise ValueError(f"invalid arity or step count in {name}")
        for limit, step in enumerate(steps, arity):
            if not isinstance(step, list) or len(step) != 3 or not identifier(step[0]):
                raise ValueError(f"invalid step in {name}")
            if not all(type(index) is int and 0 <= index < limit for index in step[1:]):
                raise ValueError(f"inputs must reference earlier values in {name}")
        if type(result) is not int or not 0 <= result < arity + len(steps):
            raise ValueError(f"invalid result register in {name}")
        output[name] = Pipeline(arity, tuple(map(tuple, steps)), result)
    return output


def vector(items):
    return uleb(len(items)) + b"".join(items)


def section(kind, payload):
    return bytes([kind]) + uleb(len(payload)) + payload


def function_type(arity):
    return b"\x60" + uleb(arity) + b"\x7f" * arity + b"\x01\x7f"


def wrapper(pipeline, indices):
    if pipeline.steps:
        body = bytearray(b"\x01" + uleb(len(pipeline.steps)) + b"\x7f")
    else:
        body = bytearray(b"\x00")
    for result, (name, left, right) in enumerate(pipeline.steps, pipeline.arity):
        body.extend(b"\x20" + uleb(left) + b"\x20" + uleb(right))  # local.get
        body.extend(b"\x10" + uleb(indices[name]))                  # call
        body.extend(b"\x21" + uleb(result))                         # local.set
    body.extend(b"\x20" + uleb(pipeline.result) + b"\x0b")
    return bytes(body)


def link(pipelines, kernels):
    # Every validated kernel has the same closed (i32,i32)->i32 ABI, so its
    # body can be copied without relocating code or rewriting local indices.
    indices = {}
    unique = {}
    for name, program in kernels.items():
        index = unique.setdefault(program.digest, (len(unique), program.body))[0]
        indices[name] = index
    arities = sorted({2} | {pipeline.arity for pipeline in pipelines.values()})
    types = {arity: index for index, arity in enumerate(arities)}
    bodies = [body for _, body in unique.values()]
    functions = [uleb(types[2])] * len(bodies)
    exports = []
    for name, pipeline in sorted(pipelines.items()):
        label = name.encode("ascii")
        exports.append(uleb(len(label)) + label + b"\x00" + uleb(len(bodies)))
        functions.append(uleb(types[pipeline.arity]))
        bodies.append(wrapper(pipeline, indices))
    binary = b"\0asm\x01\0\0\0" + b"".join([
        section(1, vector([function_type(arity) for arity in arities])),
        section(3, vector(functions)),
        section(7, vector(exports)),
        section(10, vector([uleb(len(body)) + body for body in bodies])),
    ])
    wasm.Module.validate(ENGINE, binary)
    return binary


def read_limited(path, limit):
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def compose(plan, references, proposals, output):
    """Check all used pairs before publishing a single standalone module."""
    manifest = read_limited(plan, 1024 * 1024)
    if len(manifest) > 1024 * 1024:
        raise ValueError("plan exceeds 1 MiB")
    pipelines = parse_plan(manifest)
    names = sorted({name for pipe in pipelines.values() for name, *_ in pipe.steps})
    if len(names) > 64:
        raise ValueError("expected at most 64 component names")
    output = output.resolve()
    if output == plan.resolve():
        raise ValueError("output must be distinct from the plan")
    kernels, pairs, components = {}, {}, {}
    for name in names:
        ref_path = references / f"{name}.wasm"
        new_path = proposals / f"{name}.wasm"
        cert_path = proposals / f"{name}.jsonl"
        if output in {path.resolve() for path in (ref_path, new_path, cert_path)}:
            raise ValueError("output must be distinct from component and proof files")
        reference = WasmProgram(read_limited(ref_path, 65536))
        candidate = WasmProgram(read_limited(new_path, 65536))
        anchors = (reference.digest, candidate.digest)
        if anchors not in pairs:
            if reference.binary == candidate.binary:
                interpret(reference.body, Circuit())
                pairs[anchors] = {"status": "identical"}
            else:
                pairs[anchors] = verify(reference, candidate, read_limited(cert_path, MAX_BYTES))
        components[name] = {
            "referenceSha256": reference.digest, "candidateSha256": candidate.digest,
            **pairs[anchors],
        }
        kernels[name] = candidate
    binary = link(pipelines, kernels)
    atomic_write(output, binary)
    proofs = [proof for proof in pairs.values() if proof["status"] == "verified"]
    return {
        "status": "verified",
        "planSha256": sha256(manifest).hexdigest(),
        "artifactSha256": sha256(binary).hexdigest(),
        "bytes": len(binary),
        "proofsChecked": len(proofs),
        "proofBytes": sum(p["bytes"] for p in proofs),
        "calls": sum(len(p.steps) for p in pipelines.values()),
        "exports": {name: p.arity for name, p in pipelines.items()},
        "components": components,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("references", type=Path)
    parser.add_argument("proposals", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = compose(args.plan, args.references, args.proposals, args.out)
    except (OSError, wasm.WasmtimeError, ValueError, TypeError, RecursionError) as error:
        print(json.dumps({"status": "rejected", "reason": str(error)}))
        return 2
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
