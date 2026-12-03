import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { decode } from '../src/receiver.mjs';

const rule = decode(readFileSync(0));
for (let x = 0; x < 256; x++) {
  for (let y = 0; y < 256; y++) {
    assert.equal(rule(x, y), Number(Math.abs(x - y) > 10), `x=${x} y=${y}`);
  }
}
assert.equal(decode(Uint8Array.of(1, 1, 0, 1))(0, 255), 0);
for (const packet of [[], [1], [1, 2], [2, 0, 0, 0], [1, 5, 0, 1],
                      [1, 0, 3, 1], [1, 2, 0, 2], new Array(766).fill(1)]) {
  assert.throws(() => decode(Uint8Array.from(packet)));
}
for (const x of [-1, 256, 1.5, '1']) assert.throws(() => rule(x, 0));
const largest = new Uint8Array(763);
largest[0] = 1;
largest.set([3, 254, 1], 760);
assert.equal(decode(largest)(17, 18), 18);
console.log('65536/65536');
