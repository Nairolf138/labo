"""Build and measure one release of six sensor reductions over synthetic data."""
import argparse
import gzip
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import wasmtime as wasm

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples/u32"
sys.path.insert(0, str(ROOT / "src"))
from compose import compose


def reductions(first, second, operation):
    steps = []
    count = first + second

    def reduce_group(indices):
        while len(indices) > 1:
            next_level = []
            for left, right in zip(indices[::2], indices[1::2], strict=True):
                next_level.append(count + len(steps))
                steps.append(["mean", left, right])
            indices = next_level
        return indices[0]

    left = reduce_group(list(range(first)))
    right = reduce_group(list(range(first, count)))
    steps.append([operation, left, right])
    return {"inputs": count, "steps": steps, "result": count + len(steps) - 1}


def plan():
    return {"version": 1, "pipelines": {
        "ecart_paire": reductions(2, 2, "distance"),
        "alerte_paire": reductions(2, 2, "alert"),
        "alerte_groupe": reductions(4, 4, "alert"),
        "ecart_groupe_32": reductions(16, 16, "distance"),
        "alerte_groupe_32": reductions(16, 16, "alert"),
        "variation_max": {"inputs": 3, "steps": [
            ["distance", 0, 1], ["distance", 1, 2], ["maximum", 3, 4],
        ], "result": 5},
    }}


def prepare(folder):
    folder.mkdir(parents=True, exist_ok=True)
    reference = folder / "reference"
    proposal = folder / "proposal"
    reference.mkdir(exist_ok=True)
    proposal.mkdir(exist_ok=True)
    (folder / "plan.json").write_text(json.dumps(plan(), indent=2) + "\n")
    for name in ("distance", "alert", "mean"):
        (reference / f"{name}.wasm").write_bytes(wasm.wat2wasm((FIXTURES / f"{name}.wat").read_bytes()))
    packet = subprocess.check_output(["node", ROOT / "transfer.mjs", "learn"])
    distance = subprocess.check_output(["node", ROOT / "src/lift32.mjs"], input=packet)
    (proposal / "distance.wasm").write_bytes(distance)
    subprocess.run([sys.executable, ROOT / "src/verify32.py", "fit", reference / "alert.wasm",
                    proposal / "distance.wasm", "--out", proposal / "alert.wasm"],
                   check=True, stdout=subprocess.DEVNULL)
    (proposal / "mean.wasm").write_bytes(wasm.wat2wasm((FIXTURES / "mean32.wat").read_bytes()))
    maximum = wasm.wat2wasm('''(module
      (func (export "apply") (param i32 i32) (result i32)
        local.get 0 local.get 1 local.get 0 local.get 1 i32.gt_u select))''')
    for target in (reference, proposal):
        (target / "maximum.wasm").write_bytes(maximum)
    for name in ("distance", "mean", "alert"):
        subprocess.run([sys.executable, ROOT / "src/make_certificate.py", reference / f"{name}.wasm",
                        proposal / f"{name}.wasm", "--out", proposal / f"{name}.jsonl"],
                       check=True, stdout=subprocess.DEVNULL)


def run_oracle(binary, exports):
    def group(values):
        while len(values) > 1:
            values = [(x + y) // 2 for x, y in zip(values[::2], values[1::2], strict=True)]
        return values[0]

    rng = Random(421)
    store = wasm.Store()
    module = wasm.Module(store.engine, binary)
    instance = wasm.Instance(store, module, [])
    assert not module.imports
    checks = 0
    for name, arity in exports.items():
        limit = 0xFFFFFFFF
        for args in ([0] * arity, [limit] * arity, [0] * (arity // 2) + [limit] * (arity - arity // 2),
                     *[[rng.getrandbits(32) for _ in range(arity)] for _ in range(128)]):
            if name == "variation_max":
                x, y, z = args
                expected = max(abs(x - y), abs(y - z))
            else:
                middle = arity // 2
                difference = abs(group(args[:middle]) - group(args[middle:]))
                expected = int(difference > 65537) if name.startswith("alerte") else difference
            actual = instance.exports(store)[name](store, *args) & limit
            assert actual == expected, (name, args, expected, actual)
            checks += 1
    return checks


def benchmark(folder):
    start = perf_counter()
    report = compose(folder / "plan.json", folder / "reference", folder / "proposal", folder / "telemetrie.wasm")
    elapsed = round(1000 * (perf_counter() - start), 1)
    checks = run_oracle((folder / "telemetrie.wasm").read_bytes(), report["exports"])
    solo = {"proofsChecked": 0, "proofBytes": 0, "bytes": 0}
    solo_start = perf_counter()
    with TemporaryDirectory() as work:
        manifest = Path(work) / "plan.json"
        workload = json.loads((folder / "plan.json").read_bytes())
        for name, spec in workload["pipelines"].items():
            manifest.write_text(json.dumps({"version": 1, "pipelines": {name: spec}}))
            isolated = compose(manifest, folder / "reference", folder / "proposal", Path(work) / "solo.wasm")
            for key in solo:
                solo[key] += isolated[key]
    return {
        "release": report,
        "runtimeChecks": checks,
        "batchMs": elapsed,
        "individual": solo,
        "individualMs": round((perf_counter() - solo_start) * 1000, 1),
        "proofGzipBytes": sum(len(gzip.compress(p.read_bytes(), mtime=0)) for p in sorted((folder / "proposal").glob("*.jsonl"))),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prepared", action="store_true", help="reuse the existing source binaries and proofs")
    args = parser.parse_args()
    if not args.prepared:
        prepare(args.folder)
    print(json.dumps(benchmark(args.folder), indent=2))


if __name__ == "__main__":
    main()
