"""Learn on ZipCPU sfifo, transfer to PULP cc_fifo, then synthesize and route."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import statistics
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ZIP_REVISION = "2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b"
PULP_REVISION = "e73baaec2ca665cd80c3c384e9258e35242b829c"
GUARD = "assign full_o       = (status_cnt_q == FifoDepth[UsageWidth-1:0]);"
IO = """module fifo_io #(parameter DEPTH=16, WIDTH=8)(
    input clk, reset, wr, rd, input [WIDTH-1:0] data,
    output full, empty, output [$clog2(DEPTH):0] level, output [WIDTH-1:0] head
);
"""
ZIP_IO = IO + """sfifo #(.BW(WIDTH), .LGFLEN($clog2(DEPTH))) u(
    .i_clk(clk), .i_reset(reset), .i_wr(wr), .i_rd(rd), .i_data(data),
    .o_full(full), .o_empty(empty), .o_fill(level), .o_data(head)
);
endmodule
"""
PULP_IO = IO + """cc_fifo #(.DataWidth(WIDTH), .Depth(DEPTH)) u(
    .clk_i(clk), .rst_ni(!reset), .clr_i(1'b0), .flush_i(1'b0),
    .push_i(wr), .pop_i(rd), .data_i(data),
    .full_o(full), .empty_o(empty), .usage_o(level), .data_o(head)
);
endmodule
"""


def run(args, cwd=None, timeout=180):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed\n{result.stdout[-3500:]}\n{result.stderr[-3500:]}")
    return result.stdout


def require_revision(path, expected, files):
    if run(["git", "rev-parse", "HEAD"], cwd=path).strip() != expected:
        raise ValueError(f"{path.name}: expected upstream commit {expected}")
    if run(["git", "status", "--porcelain", "--", *files], cwd=path):
        raise ValueError(f"{path.name}: source files must match the pinned commit")


def learn(rows):
    # Small, deliberately under-specified affine grammar. Neither the sign of
    # either event's effect nor the offset is given to the learner.
    fits = [
        (offset, gain_a, gain_b)
        for offset, gain_a, gain_b in product(range(-2, 3), repeat=3)
        if all(after - before == offset + gain_a * event_a + gain_b * event_b
               for before, event_a, event_b, after in rows)
    ]
    if len(fits) != 1:
        raise ValueError(f"expected a unique law, found {len(fits)}")
    return fits[0]


def policy(law, depths):
    """Enumerate all guards on the two available Booleans."""
    offset, gain_a, gain_b = law
    counts = {}
    for allowed in product((False, True), repeat=4):
        admitted = 0
        valid = True
        for depth in depths:
            for level in range(depth + 1):
                for push_request, pop_request in product((0, 1), repeat=2):
                    full = level == depth
                    admit = allowed[2 * full + pop_request]
                    push = push_request and admit
                    pop = pop_request and level > 0
                    after = level + offset + gain_a * push + gain_b * pop
                    valid &= (0 <= after <= depth and (full or admit))
                    admitted += push
        if valid:
            counts[allowed] = admitted
    if not counts:
        raise ValueError("no safe policy in this grammar")
    winner = max(counts, key=counts.__getitem__)
    return winner, len(counts)


def refusal_expression(allowed):
    blocked = {i for i, allow in enumerate(allowed) if not allow}
    if not blocked:
        return "1'b0"
    names = ("physically_full", "pop_i")
    implicants = []
    for cube in product((None, 0, 1), repeat=2):
        matches = {i for i in range(4) if all(
            fixed is None or fixed == bit for fixed, bit in zip(cube, (i >> 1, i & 1))
        )}
        if matches and matches <= blocked:
            terms = [name if fixed else f"!{name}" for name, fixed in zip(names, cube) if fixed is not None]
            implicants.append((matches, terms))
    covers = [
        [pair for i, pair in enumerate(implicants) if mask >> i & 1]
        for mask in range(1, 1 << len(implicants))
    ]
    best = min((c for c in covers if set.union(*(part[0] for part in c)) == blocked),
               key=lambda c: (sum(len(terms) for _, terms in c), len(c)))
    return " || ".join("(" + " && ".join(terms or ["1'b1"]) + ")" for _, terms in best)


def simulate(cwd, source, depth, width, trace=False, headroom=False):
    run(["iverilog", "-g2012", "-s", "bench", f"-Pbench.DEPTH={depth}", f"-Pbench.WIDTH={width}",
         "-o", "sim", str(HERE / "bench.v"), source], cwd=cwd)
    flags = [name for enabled, name in ((trace, "+trace"), (headroom, "+headroom")) if enabled]
    output = run(["vvp", "sim", *flags], cwd=cwd)
    rows = []
    measurements = {}
    for line in output.splitlines():
        label, _, payload = line.partition(" ")
        if label == "trace":
            rows.append(tuple(map(int, payload.split())))
        elif label in {"exchange", "stream", "checked"}:
            measurements[label] = list(map(int, payload.split()))
    if set(measurements) != {"exchange", "stream", "checked"} or (trace and not rows):
        raise ValueError("incomplete simulation report")
    return rows, measurements


def prepare_pulp(pulp, cwd, refusal):
    source = (pulp / "src/cc_fifo.sv").read_text()
    if source.count(GUARD) != 1:
        raise ValueError("cannot locate the unmodified upstream admission guard")
    for mode in ("original", "adapted"):
        text = source
        if mode == "adapted":
            replacement = ("wire physically_full = (status_cnt_q == FifoDepth[UsageWidth-1:0]);\n"
                           "        assign full_o = " + refusal + ";")
            text = source.replace(GUARD, replacement)
        (cwd / f"{mode}.sv").write_text(text)
        verilog = run(["sv2v", "-I", str(pulp / "include"), "-DCOMMON_CELLS_ASSERTS_OFF",
                       str(pulp / "src/cc_pkg.sv"), f"{mode}.sv"], cwd=cwd)
        (cwd / f"{mode}.v").write_text(verilog + "\n" + PULP_IO)


def formal(cwd, mode):
    run(["yowasp-yosys", "-Q", "-T", "-p",
         f"read_verilog -formal {mode}.v formal.v; chparam -set ALLOW_EXCHANGE {int(mode == 'adapted')} formal; "
         "prep -top formal -flatten; "
         "async2sync; dffunmap; memory_map; opt; "
         "sat -seq 12 -set reset 0 -set-at 1 reset 1 -prove-asserts -prove-skip 1 -verify"],
        cwd=cwd)
    return 12


def hardware(cwd, mode, depth, width, seeds):
    run(["yowasp-yosys", "-Q", "-T", "-p",
         f"read_verilog {mode}.v timing.v; chparam -set DEPTH {depth} -set WIDTH {width} timing; "
         "synth_ice40 -top timing -json netlist.json"], cwd=cwd)
    reports = []
    for seed in range(1, seeds + 1):
        run(["yowasp-nextpnr-ice40", "--hx8k", "--package", "ct256", "--json", "netlist.json",
             "--seed", str(seed), "--freq", "50", "--report", "placement.json"], cwd=cwd)
        report = json.loads((cwd / "placement.json").read_bytes())
        if len(report["fmax"]) != 1:
            raise ValueError("expected one reported clock domain")
        reports.append({
            "seed": seed,
            "mhz": next(iter(report["fmax"].values()))["achieved"],
            "cells": report["utilization"]["ICESTORM_LC"]["used"],
            "ram": report["utilization"]["ICESTORM_RAM"]["used"],
        })
    return reports


def experiment(zipcpu, pulp, cwd, seeds):
    require_revision(zipcpu, ZIP_REVISION, ["rtl/sfifo.v"])
    require_revision(pulp, PULP_REVISION, ["include/common_cells", "src/cc_fifo.sv", "src/cc_pkg.sv"])
    (cwd / "training.v").write_text((zipcpu / "rtl/sfifo.v").read_text() + "\n" + ZIP_IO)
    for name in ("timing.v", "formal.v"):
        (cwd / name).write_bytes((HERE / name).read_bytes())
    rows, _ = simulate(cwd, "training.v", 16, 8, trace=True)
    artifact = json.dumps({"affineDelta": learn(rows)}).encode()
    (cwd / "loi.json").write_bytes(artifact)
    allowed, legal = policy(json.loads(artifact)["affineDelta"], (4, 16))
    rule = refusal_expression(allowed)
    prepare_pulp(pulp, cwd, rule)
    results = {}
    for mode in ("original", "adapted", "headroom"):
        source = "original" if mode == "headroom" else mode
        reserve = int(mode == "headroom")
        results[mode] = {"sizes": {}}
        if not reserve:
            results[mode]["boundedFormalStepsIncludingReset"] = formal(cwd, mode)
        for depth, width in ((4, 8), (16, 8)):
            _, sim = simulate(cwd, f"{source}.v", depth + reserve, width, headroom=bool(reserve))
            pnr = hardware(cwd, source, depth + reserve, width, seeds)
            mhz = statistics.median(row["mhz"] for row in pnr)
            results[mode]["sizes"][f"{depth}x{width}"] = {
                "physicalDepth": depth + reserve,
                "simulation": sim, "placeAndRoute": pnr, "medianMHz": mhz,
                "modeledMillionExchangesPerSecond": mhz * sim["exchange"][0] / sim["exchange"][1],
                "modeledMillionStreamReadsPerSecond": mhz * sim["stream"][0] / sim["stream"][1],
            }
    return {"zipcpu": ZIP_REVISION, "pulp": PULP_REVISION, "observedTransitions": len(rows),
            "lawSha256": sha256(artifact).hexdigest(), **json.loads(artifact),
            "policiesConsidered": 16, "legalPolicies": legal, "refusalExpression": rule,
            "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zipcpu", type=Path, required=True)
    parser.add_argument("--pulp", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not 1 <= args.seeds <= 20:
        parser.error("seeds must be in [1, 20]")
    with TemporaryDirectory() as folder:
        report = experiment(args.zipcpu.resolve(), args.pulp.resolve(), Path(folder), args.seeds)
    text = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
