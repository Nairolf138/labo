// WebAssembly 1.0, single export apply(i32, i32) -> i32 on unsigned bytes.
import { decode } from './receiver.mjs';

function uleb(value) {
  const bytes = [];
  do {
    const low = value & 127;
    value >>>= 7;
    bytes.push(value ? low | 128 : low);
  } while (value);
  return bytes;
}

function section(id, payload) {
  return [id, ...uleb(payload.length), ...payload];
}

function moduleBytes(body, locals, table) {
  const code = [...locals, ...body, 0x0b];
  const bytes = [
    0, 97, 115, 109, 1, 0, 0, 0, // magic and version
    // Type, function, optional private memory, "apply" export, code.
    ...section(1, [1, 0x60, 2, 0x7f, 0x7f, 1, 0x7f]),
    ...section(3, [1, 0]),
    ...(table ? section(5, [1, 0, 1]) : []),
    ...section(7, [1, 5, 97, 112, 112, 108, 121, 0, 0]),
    ...section(10, [1, ...uleb(code.length), ...code]),
  ];
  if (!table) return Uint8Array.from(bytes);
  // One active data segment at offset zero in memory zero.
  const data = section(11, [1, 0, 0x41, 0, 0x0b, ...uleb(table.length), ...table]);
  return Uint8Array.from(bytes.concat(data));
}

// Positive signed LEB128 for i32.const byte literals.
function constant(n) {
  return n < 64 ? [0x41, n] : [0x41, (n & 127) | 128, n >> 7];
}

function compilePacket(packet, palette, byteInputs) {
  if (palette !== null && (!(palette instanceof Uint8Array) || palette.length !== 256)) {
    throw new Error('expected a 256-byte palette');
  }
  decode(packet);
  const get = register => [0x20, ...uleb(register)];
  const set = register => [0x21, ...uleb(register)];
  const body = [];
  if (byteInputs) {
    for (const arg of [0, 1]) body.push(...get(arg), ...constant(255), 0x71, ...set(arg));
  }
  const count = (packet.length - 1) / 3;
  for (let i = 0; i < count; i++) {
    const [op, a, b] = packet.subarray(1 + i * 3, 4 + i * 3);
    switch (op) {
      case 0: body.push(...constant(a)); break;
      case 1: // select a-b if a>b, else zero
        body.push(...get(a), ...get(b), 0x6b, ...constant(0), ...get(a), ...get(b), 0x4b, 0x1b);
        break;
      case 2:
      case 3: // select a or b using unsigned lt/gt
        body.push(...get(a), ...get(b), ...get(a), ...get(b), op === 2 ? 0x49 : 0x4b, 0x1b);
        break;
      case 4: body.push(...get(a), ...get(b), 0x4b); break;
    }
    if (i !== count - 1) body.push(...set(i + 2));
  }
  if (palette !== null) body.push(0x2d, 0, 0);
  return moduleBytes(body, count === 1 ? [0] : [1, ...uleb(count - 1), 0x7f], palette);
}

export function packetModule(packet, palette = null) {
  return compilePacket(packet, palette, true);
}

export function lift32(packet) {
  return compilePacket(packet, null, false);
}

export function tableModule(table) {
  if (!(table instanceof Uint8Array) || table.length !== 65536) throw new Error('expected a 65536-byte table');
  // Address = ((x & 255) << 8) | (y & 255). i32.load8_u uses alignment 1.
  return moduleBytes([
    0x20, 0, ...constant(255), 0x71, ...constant(8), 0x74,
    0x20, 1, ...constant(255), 0x71, 0x72, 0x2d, 0, 0,
  ], [0], table);
}
