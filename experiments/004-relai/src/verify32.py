"""Translation validation and threshold synthesis for a straight-line Wasm subset."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

import wasmtime as wasm
import z3

U32 = (1 << 32) - 1
ENGINE = wasm.Engine()
X, Y = z3.BitVecs("x y", 32)


def leb(stream, signed=False):
    """Read an integer from an already validated binary."""
    value = shift = 0
    while True:
        byte = stream.read(1)[0]
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            return value - (1 << shift) if signed and byte & 64 else value


def uleb(value):
    out = bytearray()
    while value >= 128:
        out.append(128 | (value & 127))
        value >>= 7
    out.append(value)
    return bytes(out)


def sections(binary):
    stream = BytesIO(binary[8:])
    while kind := stream.read(1):
        yield kind, stream.read(leb(stream))


def predicate(condition):
    return z3.If(condition, z3.BitVecVal(1, 32), z3.BitVecVal(0, 32))


def shift_right(a, b):
    # WebAssembly masks shift counts to five or six bits.
    return z3.LShR(a, b & (a.size() - 1))


# Only total, side-effect-free instructions with the following exact semantics.
BINARY = {
    0x46: lambda a, b: predicate(a == b),  # i32.eq
    0x49: lambda a, b: predicate(z3.ULT(a, b)),
    0x4B: lambda a, b: predicate(z3.UGT(a, b)),
    0x56: lambda a, b: predicate(z3.UGT(a, b)),  # i64.gt_u
    0x6A: lambda a, b: a + b,
    0x6B: lambda a, b: a - b,
    0x71: lambda a, b: a & b,
    0x72: lambda a, b: a | b,
    0x73: lambda a, b: a ^ b,
    0x76: shift_right,
    0x7C: lambda a, b: a + b,  # i64.add
    0x88: shift_right,         # i64.shr_u
}


def interpret(body):
    stream = BytesIO(body)
    registers = [X, Y]
    for _ in range(leb(stream)):
        count = leb(stream)
        kind = stream.read(1)
        if kind not in (b'\x7e', b'\x7f') or len(registers) + count > 512:
            raise ValueError("unsupported locals")
        registers.extend([z3.BitVecVal(0, 32 if kind == b'\x7f' else 64)] * count)
    stack = []
    while True:
        op = stream.read(1)[0]
        if op == 0x0B:  # function end, no structured control flow admitted
            if len(stack) != 1 or stream.read(1):
                raise ValueError("unexpected function end")
            return stack[0]
        if op in BINARY:
            right = stack.pop()
            stack.append(BINARY[op](stack.pop(), right))
        elif op == 0x20:
            stack.append(registers[leb(stream)])
        elif op == 0x21:
            registers[leb(stream)] = stack.pop()
        elif op in (0x41, 0x42):
            stack.append(z3.BitVecVal(leb(stream, signed=True), 32 if op == 0x41 else 64))
        elif op == 0x1B:
            condition, otherwise, then = stack.pop(), stack.pop(), stack.pop()
            stack.append(z3.If(condition != 0, then, otherwise))
        elif op == 0xAD:
            stack.append(z3.ZeroExt(32, stack.pop()))
        elif op == 0xA7:
            stack.append(z3.Extract(31, 0, stack.pop()))
        else:
            raise ValueError(f"unsupported Wasm opcode 0x{op:02x}")


class Program:
    def __init__(self, binary):
        self.binary = bytes(binary)
        if len(self.binary) > 65536:
            raise ValueError("Wasm module exceeds 64 KiB")
        wasm.Module.validate(ENGINE, self.binary)
        for kind, payload in sections(self.binary):
            if kind not in (b'\x00', b'\x01', b'\x03', b'\x07', b'\x0a'):
                raise ValueError(f"unsupported Wasm section {kind[0]}")
            if kind == b'\x0a':
                code = BytesIO(payload)
                if leb(code) != 1:
                    raise ValueError("expected exactly one function body")
                self.body = code.read(leb(code))
        module = wasm.Module(ENGINE, self.binary)
        exports = module.exports
        if len(exports) != 1 or exports[0].name != "apply" or not isinstance(exports[0].type, wasm.FuncType):
            raise ValueError("expected one exported function named apply")
        signature = exports[0].type
        if list(map(str, signature.params)) != ["i32", "i32"] or list(map(str, signature.results)) != ["i32"]:
            raise ValueError("expected apply(i32, i32) -> i32")
        self.term = interpret(self.body)
        self.store = wasm.Store(ENGINE)
        self.function = wasm.Instance(self.store, module, []).exports(self.store)["apply"]
        self.digest = sha256(self.binary).hexdigest()

    @classmethod
    def load(cls, path):
        data = path.read_bytes()
        return cls(wasm.wat2wasm(data) if path.suffix == ".wat" else data)

    def run(self, x, y):
        return self.function(self.store, x, y) & U32

    def threshold(self, limit):
        # Five-byte signed LEB32 preserves the unsigned bit pattern of limit.
        immediate = bytes(128 | ((limit >> shift) & 127) for shift in (0, 7, 14, 21))
        immediate += bytes([(limit >> 28) | (112 if limit >> 31 else 0)])
        body = self.body[:-1] + b'\x41' + immediate + b'\x4b\x0b'
        binary = bytearray(self.binary[:8])
        for kind, payload in sections(self.binary):
            if kind == b'\x0a':
                payload = b'\x01' + uleb(len(body)) + body
            binary.extend(kind + uleb(len(payload)) + payload)
        return Program(binary)


def check(reference, candidate, deadline, query=None):
    solver = z3.SolverFor("QF_BV")
    solver.add(reference.term != candidate.term)
    if query is not None:
        atomic_write(query, ("(set-logic QF_BV)\n" + solver.to_smt2()).encode())
    report = {"referenceSha256": reference.digest, "candidateSha256": candidate.digest}
    remaining_ms = int((deadline - monotonic()) * 1000)
    if remaining_ms < 1:
        return {**report, "status": "inconclusive", "reason": "timeout"}
    solver.set(timeout=remaining_ms)
    decision = solver.check()
    if decision == z3.unsat:
        return {**report, "status": "equivalent"}
    if decision != z3.sat:
        return {**report, "status": "inconclusive", "reason": solver.reason_unknown()}
    model = solver.model()
    x, y = [model.eval(v, model_completion=True).as_long() for v in (X, Y)]
    actual, expected = candidate.run(x, y), reference.run(x, y)
    if actual == expected or any(model.eval(p.term).as_long() != value for p, value in
                                 [(reference, expected), (candidate, actual)]):
        raise RuntimeError("symbolic result disagrees with Wasmtime replay")
    return {**report, "status": "different", "witness": {"x": x, "y": y, "reference": expected, "candidate": actual}}


def fit(reference, basis, deadline):
    low, high = 0, U32
    attempts = []
    provenance = {"referenceSha256": reference.digest, "basisSha256": basis.digest, "attempts": attempts}
    while low <= high:
        threshold = (low + high) // 2
        candidate = basis.threshold(threshold)
        report = check(reference, candidate, deadline)
        attempts.append({"threshold": threshold, **report})
        if report["status"] == "equivalent":
            return candidate, {**provenance, "status": "equivalent", "threshold": threshold, "candidateSha256": candidate.digest}
        if report["status"] == "inconclusive":
            return None, {**provenance, "status": "inconclusive"}
        witness = report["witness"]
        value = basis.run(witness["x"], witness["y"])
        if witness["reference"] == 0:
            low = max(low, value)
        elif witness["reference"] == 1:
            high = min(high, value - 1)
        else:
            break
    return None, {**provenance, "status": "no-threshold"}


def atomic_write(path, data):
    out = NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(out.name)
    try:
        with out:
            out.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("check", "fit"):
        sub = commands.add_parser(command)
        sub.add_argument("reference", type=Path)
        sub.add_argument("program", type=Path)
        sub.add_argument("--timeout-ms", type=int, default=10000)
        if command == "fit":
            sub.add_argument("--out", type=Path, required=True)
        else:
            sub.add_argument("--smt2", type=Path)
    args = parser.parse_args()
    if not 1 <= args.timeout_ms <= 2147483647:
        parser.error("timeout must be in [1, 2147483647] ms")
    try:
        dest = args.out if args.command == "fit" else args.smt2
        if dest and any(dest.resolve() == p.resolve() for p in (args.reference, args.program)):
            raise ValueError("output must be distinct from both inputs")
        reference, program = Program.load(args.reference), Program.load(args.program)
        deadline = monotonic() + args.timeout_ms / 1000
        if args.command == "check":
            report = check(reference, program, deadline, args.smt2)
        else:
            result, report = fit(reference, program, deadline)
            if result is not None:
                atomic_write(args.out, result.binary)
    except (ValueError, OSError, wasm.WasmtimeError, z3.Z3Exception) as error:
        report = {"status": "error", "reason": str(error)}
    print(json.dumps(report))
    return {"equivalent": 0, "different": 1, "no-threshold": 1}.get(report["status"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
