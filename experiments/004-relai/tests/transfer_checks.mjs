import assert from 'node:assert/strict';
import { decode } from '../src/receiver.mjs';
import { emit, importOperation, screen, synthesize } from '../src/synthesis.mjs';
import { certify } from '../transfer.mjs';

const distance = importOperation(Uint8Array.of(1, 3, 0, 1, 2, 0, 1, 1, 2, 3));
assert.throws(() => importOperation(Uint8Array.of(1, 2, 2, 0)));
const samples = [[5, 2], [2, 5]];
assert.deepEqual(screen(distance, samples, [0, 0]), { accept: true, instructions: 6 });
assert.equal(screen(distance, samples, [0, 1]).accept, false);
assert.equal(screen(distance, [samples[0], samples[0]], [1, 1]).accept, false);
const raw = emit({ op: distance, left: { literal: 5 }, right: { input: 0 } });
assert.equal(certify(raw, x => Math.abs(5 - x)), null);
assert.deepEqual(certify(raw, () => 0), [0, 0]);
assert.equal(decode(emit({ input: 1 }))(11, 99), 99);

for (const workLimit of [0, 1, 10, 31, 32]) {
  const report = synthesize({ samples, outputs: [37, 37], literals: [], budget: 10, workLimit, extra: [distance] });
  assert.ok(report.instructions <= workLimit);
  assert.ok(report.candidates <= 10);
}
