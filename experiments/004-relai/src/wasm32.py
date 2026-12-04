"""Validate and interpret the straight-line WebAssembly subset used by Relai."""
from hashlib import sha256
from io import BytesIO

from pathlib import Path
from tempfile import NamedTemporaryFile

import wasmtime as wasm

U32 = (1 << 32) - 1
ENGINE = wasm.Engine()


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


def interpret(body, ops):
    stream = BytesIO(body)
    registers = list(ops.inputs)
    for _ in range(leb(stream)):
        count = leb(stream)
        kind = stream.read(1)
        if kind not in (b'\x7e', b'\x7f') or len(registers) + count > 512:
            raise ValueError("unsupported locals")
        registers.extend([ops.constant(0, 32 if kind == b'\x7f' else 64)] * count)
    stack = []
    while True:
        op = stream.read(1)[0]
        if op == 0x0B:  # function end, no structured control flow admitted
            if len(stack) != 1 or stream.read(1):
                raise ValueError("unexpected function end")
            return stack[0]
        if op in ops.binary:
            right = stack.pop()
            stack.append(ops.binary[op](stack.pop(), right))
        elif op == 0x20:
            stack.append(registers[leb(stream)])
        elif op == 0x21:
            registers[leb(stream)] = stack.pop()
        elif op in (0x41, 0x42):
            stack.append(ops.constant(leb(stream, signed=True), 32 if op == 0x41 else 64))
        elif op == 0x1B:
            condition, otherwise, then = stack.pop(), stack.pop(), stack.pop()
            stack.append(ops.select(condition, then, otherwise))
        elif op == 0xAD:
            stack.append(ops.extend(stack.pop()))
        elif op == 0xA7:
            stack.append(ops.wrap(stack.pop()))
        else:
            raise ValueError(f"unsupported Wasm opcode 0x{op:02x}")


class WasmProgram:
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
        self.store = wasm.Store(ENGINE)
        self.function = wasm.Instance(self.store, module, []).exports(self.store)["apply"]
        self.digest = sha256(self.binary).hexdigest()

    @classmethod
    def load(cls, path):
        data = path.read_bytes()
        return cls(wasm.wat2wasm(data) if path.suffix == ".wat" else data)

    def run(self, x, y):
        return self.function(self.store, x, y) & U32


def atomic_write(path, data):
    out = NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(out.name)
    try:
        with out:
            out.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
