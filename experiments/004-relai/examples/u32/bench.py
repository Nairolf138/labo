"""Reproduce the 32-bit transfer, fitting, negative controls and random baseline."""
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from verify32 import Program, check, fit  # noqa: E402


def main():
    packet = subprocess.check_output(["node", ROOT / "transfer.mjs", "learn"])
    lifted = Program(subprocess.check_output(["node", ROOT / "src/lift32.mjs"], input=packet))
    distance = Program.load(HERE / "distance.wat")
    alert = Program.load(HERE / "alert.wat")
    mean = Program.load(HERE / "mean.wat")
    rare = Program.load(HERE / "mean-rare.wat")
    rng = Random(421)
    misses = 0
    for _ in range(100000):
        x, y = rng.getrandbits(32), rng.getrandbits(32)
        misses += mean.run(x, y) != rare.run(x, y)
    print(json.dumps({"randomPairs": 100000, "differencesObserved": misses}), flush=True)

    for label, ref, proposed in [
        ("lift", distance, lifted),
        ("mean32", mean, Program.load(HERE / "mean32.wat")),
        ("mean-wrap", mean, Program.load(HERE / "mean-wrap.wat")),
        ("mean-rare", mean, rare),
    ]:
        print(json.dumps({"case": label, **check(ref, proposed, monotonic() + 10)}))
    result, report = fit(alert, lifted, monotonic() + 10)
    print(json.dumps({"case": "fit", "bytes": len(result.binary) if result else None, **report}))


if __name__ == "__main__":
    main()
