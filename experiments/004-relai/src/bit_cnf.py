"""Build the canonical CNF for disagreement between two Relai Wasm binaries."""
from functools import reduce

from wasm32 import interpret


class Circuit:
    def __init__(self):
        # Wire 1 is true. The sign of a literal represents negation.
        self.clauses = [(1,)]
        self.count = 65
        self.inputs = (tuple(range(2, 34)), tuple(range(34, 66)))
        self.gates = {}
        self.binary = {
            0x46: lambda a, b: self.boolean(-self.reduce_or(self.bitwise(self.xor, a, b))),
            0x49: lambda a, b: self.boolean(self.less(a, b)),
            0x4B: lambda a, b: self.boolean(self.less(b, a)),
            0x56: lambda a, b: self.boolean(self.less(b, a)),
            0x6A: self.add,
            0x6B: lambda a, b: self.add(a, tuple(-x for x in b), carry=1),
            0x71: lambda a, b: self.bitwise(self.and_, a, b),
            0x72: lambda a, b: self.bitwise(self.or_, a, b),
            0x73: lambda a, b: self.bitwise(self.xor, a, b),
            0x76: self.shift_right,
            0x7C: self.add,
            0x88: self.shift_right,
        }

    def gate(self, op, args, clauses):
        key = (op, *args)
        if key not in self.gates:
            if self.count >= 100000:
                raise ValueError("circuit exceeds 100000 variables")
            self.count += 1
            self.gates[key] = self.count
            self.clauses.extend(clauses(self.count))
        return self.gates[key]

    def and_(self, a, b):
        if a == -1 or b == -1 or a == -b:
            return -1
        if a == 1 or a == b:
            return b
        if b == 1:
            return a
        return self.gate("and", tuple(sorted((a, b))),
                         lambda r: [(a, -r), (b, -r), (-a, -b, r)])

    def or_(self, a, b):
        return -self.and_(-a, -b)

    def xor(self, a, b):
        if abs(a) == 1:
            return -b if a == 1 else b
        if abs(b) == 1:
            return -a if b == 1 else a
        if abs(a) == abs(b):
            return 1 if a != b else -1
        sign = -1 if (a < 0) != (b < 0) else 1
        a, b = sorted((abs(a), abs(b)))
        return sign * self.gate("xor", (a, b), lambda r: [
            (a, b, -r), (-a, -b, -r), (a, -b, r), (-a, b, r),
        ])

    def mux(self, condition, then, otherwise):
        return self.or_(self.and_(condition, then), self.and_(-condition, otherwise))

    def reduce_or(self, bits):
        return reduce(self.or_, bits, -1)

    @staticmethod
    def bitwise(op, a, b):
        return tuple(op(x, y) for x, y in zip(a, b, strict=True))

    @staticmethod
    def boolean(literal):
        return (literal,) + (-1,) * 31

    @staticmethod
    def constant(value, width):
        return tuple(1 if (value >> i) & 1 else -1 for i in range(width))

    @staticmethod
    def extend(value):
        return value + (-1,) * 32

    @staticmethod
    def wrap(value):
        return value[:32]

    def select(self, condition, then, otherwise):
        enabled = self.reduce_or(condition)
        return tuple(self.mux(enabled, a, b) for a, b in zip(then, otherwise, strict=True))

    def add(self, a, b, carry=-1):
        output = []
        for x, y in zip(a, b, strict=True):
            different = self.xor(x, y)
            output.append(self.xor(different, carry))
            carry = self.or_(self.and_(x, y), self.and_(different, carry))
        return tuple(output)

    def less(self, a, b):
        result = -1
        for x, y in zip(a, b, strict=True):
            result = self.mux(self.xor(x, y), y, result)
        return result

    def shift_right(self, value, count):
        width = len(value)
        for i in range(width.bit_length() - 1):
            offset = 1 << i
            shifted = value[offset:] + (-1,) * offset
            value = tuple(self.mux(count[i], a, b) for a, b in zip(shifted, value, strict=True))
        return value


def disagreement(reference, candidate):
    circuit = Circuit()
    expected = interpret(reference.body, circuit)
    actual = interpret(candidate.body, circuit)
    differs = circuit.reduce_or(circuit.bitwise(circuit.xor, expected, actual))
    return circuit.count, [*circuit.clauses, (differs,)]
