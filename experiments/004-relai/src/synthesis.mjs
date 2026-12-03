// Enumerate expressions in order of tree size, merging equal sample outputs.
import { decode } from './receiver.mjs';

export const primitives = [
  { code: 1, run: (a, b) => Math.max(0, a - b) },
  { code: 2, run: Math.min, commutative: true },
  { code: 3, run: Math.max, commutative: true },
  { code: 4, run: (a, b) => Number(a > b) },
];

// A received packet is a binary operation. Its inputs may be any expressions.
export function importOperation(packet) {
  const copy = Uint8Array.from(packet);
  return { packet: copy, run: decode(copy) };
}

// A hypothesis about factorization: if two distinct inputs give the same
// fragment value, the task must give the same answer on both to pass.
export function screen(op, samples, outputs) {
  const fibers = new Map();
  let repeated = false;
  let instructions = 0;
  for (let i = 0; i < samples.length; i++) {
    const [x, y] = samples[i];
    const value = op.run(x, y);
    instructions += (op.packet.length - 1) / 3;
    const pair = x * 256 + y;
    const prior = fibers.get(value);
    if (!prior) fibers.set(value, { pair, output: outputs[i] });
    else if (prior.output !== outputs[i]) return { accept: false, instructions };
    else if (prior.pair !== pair) repeated = true;
  }
  return { accept: repeated, instructions };
}

// Lower an expression to ordinary Relai v1, sharing identical instructions.
export function emit(expression) {
  const instructions = [];
  const registers = new Map();
  function append(code, a, b) {
    const key = (code << 16) | (a << 8) | b;
    if (registers.has(key)) return registers.get(key);
    if (instructions.length >= 254) throw new RangeError('expanded graph too large');
    const register = instructions.length + 2;
    instructions.push([code, a, b]);
    registers.set(key, register);
    return register;
  }
  function visit(term) {
    if ('input' in term) return term.input;
    if ('literal' in term) return append(0, term.literal, 0);
    const a = visit(term.left);
    const b = visit(term.right);
    const packet = term.op.packet;
    if (!packet) return append(term.op.code, a, b);
    const local = [a, b];
    for (let i = 1; i < packet.length; i += 3) {
      const [code, x, y] = packet.subarray(i, i + 3);
      local.push(code === 0 ? append(0, x, 0) : append(code, local[x], local[y]));
    }
    return local.at(-1);
  }
  const output = visit(expression);
  // A projection or a reused earlier register must still be the final value.
  if (!instructions.length || output !== instructions.length + 1) {
    if (instructions.length >= 254) throw new RangeError('expanded graph too large');
    instructions.push([2, output, output]);
  }
  return Uint8Array.of(1, ...instructions.flat());
}

export function synthesize({ samples, outputs, literals, budget, workLimit = Infinity, extra = [] }) {
  const operators = [...primitives, ...extra];
  const layers = [[]];
  const seen = new Set();
  const target = Buffer.from(outputs).toString('latin1');
  let candidates = 0;
  let instructions = 0;
  let solution = null;

  function record(layer, term, values) {
    const signature = Buffer.from(values).toString('latin1');
    if (signature === target) solution = term;
    if (seen.has(signature)) return;
    seen.add(signature);
    layer.push({ term, values, id: seen.size });
  }
  for (let input = 0; input < 2; input++) {
    record(layers[0], { input }, samples.map(pair => pair[input]));
  }
  for (const literal of literals) {
    record(layers[0], { literal }, samples.map(() => literal));
  }

  search: for (let size = 1; !solution && candidates < budget; size++) {
    const next = [];
    for (let i = 0; i < size; i++) {
      for (const left of layers[i]) {
        for (const right of layers[size - i - 1]) {
          for (const op of operators) {
            if (op.commutative && left.id > right.id) continue;
            const cost = samples.length * (op.packet ? (op.packet.length - 1) / 3 : 1);
            if (candidates === budget || instructions + cost > workLimit) break search;
            candidates++;
            instructions += cost;
            const values = left.values.map((a, k) => op.run(a, right.values[k]));
            record(next, { op, left: left.term, right: right.term }, values);
            if (solution) break search;
          }
        }
      }
    }
    layers.push(next);
    // All possible sample signatures have been explored if the search is
    // closed under pairing any two previously discovered values.
    if (!next.length && size >= 2 * layers.findLastIndex(layer => layer.length) + 1) break;
  }
  return { solution, candidates, instructions };
}

// Rank internal subexpressions by saved operations across distinct solutions.
// A pattern receives at most one vote from each training task.
export function mine(solutions) {
  const patterns = new Map();
  for (const solution of solutions) {
    const local = new Set();
    function visit(term) {
      if (!term.op) return;
      if (term !== solution) {
        const packet = emit(term);
        const length = (packet.length - 1) / 3;
        const key = Buffer.from(packet).toString('hex');
        if (length >= 2 && !local.has(key)) {
          local.add(key);
          const entry = patterns.get(key) ?? { packet, tasks: 0, length, key };
          entry.tasks++;
          patterns.set(key, entry);
        }
      }
      visit(term.left);
      visit(term.right);
    }
    visit(solution);
  }
  return [...patterns.values()].filter(p => p.tasks >= 2).sort((a, b) =>
    b.tasks * (b.length - 1) - a.tasks * (a.length - 1) || a.key.localeCompare(b.key))[0];
}
