"""Measure standalone Wasm ports, including learning, checking and file I/O."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import random
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

PORT = Path(__file__).resolve().parents[1] / "src" / "port.mjs"


def measure(files, strategy, folder):
    baseline = strategy == "tables"
    cmd = ["node", PORT, "--out", folder, "--strategy", "plain" if baseline else strategy,
           "--work", "0" if baseline else "250000", "--total-work", "4000000"]
    for threshold in (8, 24, 64, 128):
        cmd.extend(["--literal", str(threshold)])
    start = perf_counter()
    proc = subprocess.run([*cmd, *files], capture_output=True, check=True, text=True)
    elapsed = (perf_counter() - start) * 1000
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    modes = Counter(row["mode"] for row in rows)
    return {
        "programs": modes["program"], "palettes": modes["palette"], "tables": modes["table"],
        "work": sum(row["search"] + row["probes"] for row in rows),
        "wasmChecks": sum(row["wasmChecks"] for row in rows),
        "bytes": sum(row["bytes"] for row in rows),
        "gzip": sum(len(gzip.compress((folder / r["file"]).read_bytes(), compresslevel=9, mtime=0)) for r in rows),
    }, elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    files = sorted(args.directory.glob("*.lut"))
    if not files:
        parser.error("expected .lut files")
    mixed = files.copy()
    random.Random(421).shuffle(mixed)
    with TemporaryDirectory() as temp:
        for label, sequence in (("ordered", files), ("mixed", mixed)):
            for strategy in ("tables", "plain", "operators", "palette"):
                times = []
                for _ in range(3):
                    report, ms = measure(sequence, strategy, Path(temp))
                    times.append(ms)
                print(json.dumps({"order": label, "strategy": strategy, **report,
                                  "medianMs": round(median(times))}), flush=True)


if __name__ == "__main__":
    main()
