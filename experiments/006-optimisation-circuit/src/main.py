"""Reproduce the fixed-budget Ethernet circuit competition."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import time

from check import prove, yosys
from discover import rewrite

TOP = "axis_eth_fcs_check"
REVISION = "77320a9471d19c7dd383914bc049e02d9f4f1ffb"
HASHES = {"axis_eth_fcs_check.v": "af5c29694f070a5fe550e46557ac07d1f4e276767a275bdcfbb379072cd48a9b",
          "lfsr.v": "5502c8203b0dfc7246c1a2de93e60c199ded3c1d7840b106350d714f72a9a079"}
SELECT = (11, 23, 37)
CONFIRM = (101, 103, 107)
LIMIT = 300
ARMS = ("upstream", "pairs", "groups")
READ = f"read_slang -j 1 --top {TOP} lfsr.v design.v"


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + usage.ru_stime + usage.ru_utime


def checked_sources(directory, source, style):
    for name, digest in HASHES.items():
        data = (source / "rtl" / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"source hash mismatch for {name}")
        (directory / name).write_bytes(data)
    original = (directory / f"{TOP}.v").read_text()
    marker = '.STYLE("AUTO")'
    if original.count(marker) != 1:
        raise ValueError("expected one upstream style selector")
    (directory / "design.v").write_text(original.replace(marker, f'.STYLE("{style}")'))


def prove_style(directory):
    scripts = [f"read_slang -j 1 --top {TOP} lfsr.v {TOP}.v; prep -top {TOP}; "
               f"rename {TOP} gold; design -stash original",
               f"{READ}; prep -top {TOP}; rename {TOP} gate; design -copy-from original gold",
               "equiv_make gold gate equiv; prep -top equiv; equiv_simple; equiv_status -assert"]
    yosys(directory, "; ".join(scripts), "style-proof.log")


def prepare(directory, source, style, settings):
    directory.mkdir()
    checked_sources(directory, source, style)
    prove_style(directory)
    yosys(directory, f"{READ}; synth_ice40 -top {TOP} {settings} -run begin:map_luts; "
          "delete =A:whitebox; write_json before.json", "prepare.log")
    m = json.loads((directory / "before.json").read_bytes())["modules"][TOP]
    for i, cell in enumerate(m["cells"].values()):
        if cell["type"].startswith("SB_DFF"):
            cell["attributes"]["obs_reg"] = f"r{i}"
    return m


def write_module(path, m):
    path.write_text(json.dumps({"modules": {TOP: m}}, separators=(",", ":")))


def map_to_device(directory, module, settings):
    write_module(directory / "proposal.json", module)
    yosys(directory, "read_verilog -D ICE40_HX -lib -specify +/ice40/cells_sim.v; "
          f"read_json proposal.json; hierarchy -top {TOP}; opt_clean; "
          f"synth_ice40 -top {TOP} {settings} -run map_luts: -json mapped.json", "map.log")


def routes(directory, seeds):
    measurements = []
    for seed in seeds:
        path = directory / f"route-{seed}.json"
        with (directory / f"route-{seed}.log").open("w") as log:
            subprocess.run(["yowasp-nextpnr-ice40", "--hx8k", "--package", "ct256",
                            "--json", "mapped.json", "--freq", "80", "--timing-allow-fail",
                            "--seed", str(seed), "--report", path.name],
                           cwd=directory, check=True, stdout=log, stderr=subprocess.STDOUT)
        report = json.loads(path.read_bytes())
        clock, = report["fmax"].values()
        area = report["utilization"]
        measurements.append({"seed": seed, "mhz": clock["achieved"],
                             "cells": area["ICESTORM_LC"]["used"],
                             "ram": area["ICESTORM_RAM"]["used"],
                             "dsp": sum(v["used"] for k, v in area.items() if "DSP" in k)})
    return measurements


def admissible(measurements):
    return all(r["mhz"] >= 80 and r["ram"] == r["dsp"] == 0 for r in measurements)


def score(row):
    routes_ = row["selection"]
    return (max(r["cells"] for r in routes_), -min(r["mhz"] for r in routes_), row["variant"])


def budget(start):
    elapsed = cpu() - start
    if elapsed > LIMIT:
        raise RuntimeError(f"CPU budget exceeded ({elapsed:.1f} s)")
    return round(elapsed, 3)


def run_arm(root, source, arm):
    start = cpu()
    directory = root / arm
    directory.mkdir()
    prepared = {}
    variants = []
    for variant in range(6):
        tick = cpu()
        style = "REDUCTION" if arm == "upstream" and variant >= 3 else "LOOP"
        setting = ("", "-dff", "-nodffe")[variant % 3] if arm == "upstream" else ""
        key = (style, setting)
        if key not in prepared:
            prepared[key] = prepare(directory / f"source-{variant}", source, style, setting)
        before = prepared[key]
        trial = directory / str(variant)
        trial.mkdir()
        candidate = copy.deepcopy(before)
        trace = []
        if arm != "upstream":
            trace = rewrite(candidate, 2 if arm == "pairs" else 4, variant)
        (trial / "discovery.json").write_text(json.dumps(trace, indent=2))
        map_to_device(trial, candidate, setting)
        measurements = routes(trial, SELECT)
        elapsed = budget(start)
        row = {"variant": variant, "style": style, "setting": setting, "selection": measurements,
               "cpu_s": round(cpu() - tick, 3), "cumulative_cpu_s": elapsed}
        variants.append(row)
        print(arm, variant, score(row)[:2], elapsed, flush=True)

    eligible = [row for row in variants if admissible(row["selection"])]
    result = {"variants": variants, "finalist": None}
    if eligible:
        winner = min(eligible, key=score)
        index = winner["variant"]
        trial = directory / str(index)
        before = prepared[winner["style"], winner["setting"]]
        mapped = json.loads((trial / "mapped.json").read_bytes())["modules"][TOP]
        proof = prove(trial, before, mapped)
        confirmation = routes(trial, CONFIRM)
        result["finalist"] = {"variant": index, "confirmation": confirmation,
                              "qualifies": admissible(confirmation), "proof": proof}
    result["cpu_s"] = budget(start)
    return result


def verdict(arms):
    if any(a["finalist"] is None or not a["finalist"]["qualifies"] for a in arms.values()):
        return "inconclusive"
    finalists = {name: max(r["cells"] for r in arm["finalist"]["confirmation"])
                 for name, arm in arms.items()}
    reference = min(score(v)[0] for name in ("upstream", "pairs")
                    for v in arms[name]["variants"] if admissible(v["selection"]))
    return ("success" if finalists["groups"] < min(reference, finalists["upstream"], finalists["pairs"])
            else "no_strict_gain")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="pinned verilog-ethernet checkout")
    parser.add_argument("--out", type=Path, required=True, help="new directory for netlists, proofs and routes")
    args = parser.parse_args()
    root = args.out.resolve()
    root.mkdir()
    report = {"revision": REVISION, "source_sha256": HASHES, "limit_cpu_s_per_arm": LIMIT,
              "tools": {}, "arms": {}}
    for cmd in ("yowasp-yosys", "yowasp-nextpnr-ice40"):
        v = subprocess.check_output([cmd, "--version"], text=True, stderr=subprocess.STDOUT)
        report["tools"][cmd] = v.strip()
    for arm in ARMS:
        report["arms"][arm] = run_arm(root, args.source.resolve(), arm)
        (root / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    report["verdict"] = verdict(report["arms"])
    (root / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["verdict"])


if __name__ == "__main__":
    main()
