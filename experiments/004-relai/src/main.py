"""Encode a Relai v1 graph from standard input as a binary packet on stdout."""

import json
import sys


def encode(nodes: list) -> bytes:
    if type(nodes) is not list or not 1 <= len(nodes) <= 254:
        raise ValueError("expected 1 to 254 nodes")
    packet = bytearray([1])
    for destination, node in enumerate(nodes, start=2):
        if type(node) is not list or len(node) != 3:
            raise ValueError(f"register {destination}: expected a triple")
        if any(type(field) is not int or not 0 <= field <= 255 for field in node):
            raise ValueError(f"register {destination}: expected unsigned bytes")
        op, a, b = node
        if op == 0:
            if b != 0:
                raise ValueError(f"register {destination}: reserved field must be zero")
        elif op not in (1, 2, 3, 4):
            raise ValueError(f"register {destination}: unknown opcode")
        elif max(a, b) >= destination:
            raise ValueError(f"register {destination}: undefined operand")
        packet.extend(node)
    return bytes(packet)


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(encode(json.load(sys.stdin)))
    except ValueError as error:
        sys.exit(str(error))
