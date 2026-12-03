import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

export function decode(packet) {
  if (!(packet instanceof Uint8Array) || packet.length < 4 ||
      packet.length > 763 || (packet.length - 1) % 3 !== 0) {
    throw new Error('invalid packet length or format');
  }
  if (packet[0] !== 1) throw new Error('unknown version');
  const nodes = [];
  for (let i = 1; i < packet.length; i += 3) {
    const [op, a, b] = packet.subarray(i, i + 3);
    const destination = nodes.length + 2;
    if (op > 4) throw new Error('unknown opcode');
    if (op === 0 && b !== 0) throw new Error('invalid literal');
    if (op !== 0 && Math.max(a, b) >= destination) throw new Error('undefined operand');
    nodes.push([op, a, b]);
  }
  return (x, y) => {
    const values = [x, y];
    if (!values.every(v => Number.isInteger(v) && v >= 0 && v <= 255)) {
      throw new Error('expected two unsigned bytes');
    }
    for (const [op, a, b] of nodes) {
      switch (op) {
        case 0: values.push(a); break;
        case 1: values.push(Math.max(0, values[a] - values[b])); break;
        case 2: values.push(Math.min(values[a], values[b])); break;
        case 3: values.push(Math.max(values[a], values[b])); break;
        case 4: values.push(Number(values[a] > values[b])); break;
      }
    }
    return values.at(-1);
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const args = process.argv.slice(2);
    if (args.length !== 2 || !args.every(s => /^\d+$/.test(s))) {
      throw new Error('usage: node receiver.mjs X Y < packet');
    }
    console.log(decode(readFileSync(0))(...args.map(Number)));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
