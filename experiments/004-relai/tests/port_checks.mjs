import assert from 'node:assert/strict';
import { port } from '../src/port.mjs';
import { decode } from '../src/receiver.mjs';
import { packetModule } from '../src/wasm.mjs';

function load(bytes) {
  const module = new WebAssembly.Module(bytes);
  assert.deepEqual(WebAssembly.Module.imports(module), []);
  return new WebAssembly.Instance(module).exports.apply;
}

function table(rule) {
  return Uint8Array.from({ length: 65536 }, (_, i) => rule(i >> 8, i & 255));
}

// Cross the single-byte LEB128 boundary for both locals and literals.
const nodes = Array.from({ length: 253 }, (_, i) => [0, i, 0]);
nodes.push([4, 254, 1]);
const packet = Uint8Array.of(1, ...nodes.flat());
const compiled = load(packetModule(packet));
const reference = decode(packet);
for (let y = 0; y < 256; y++) assert.equal(compiled(0, y), reference(0, y));
assert.throws(() => packetModule(Uint8Array.of(1, 2, 0, 5)));
assert.throws(() => port(new Uint8Array(65535)));

const rare = table((x, y) => Number(x === 255 && y === 254));
const result = port(rare, { work: 400 });
assert.equal(result.mode, 'table');
assert.ok(result.stats.counterexamples.some(([x, y]) => x === 255 && y === 254));
assert.equal(load(result.bytes)(511, -2), 1);
// The target breaks a valid factorization near the end of the scan.
const basis = table((x, y) => Math.min(x, y));
const nearMatch = table((x, y) => Number(Math.min(x, y) > 10));
nearMatch[65534] ^= 1;
const library = [{ packet: Uint8Array.of(1, 2, 0, 1), table: basis }];
const near = port(nearMatch, { library, work: 65600 });
assert.equal(near.mode, 'table');
assert.ok(near.stats.probes + near.stats.search <= 65600);
assert.equal(load(near.bytes)(255, 254), nearMatch[65534]);

const gamma = table((x, y) => Math.round(Math.min(x, y) ** 2 / 255));
const good = port(gamma, { library, work: 65544 });
assert.equal(good.mode, 'palette');
assert.equal(good.stats.wasmChecks, 65536);
assert.equal(port(gamma, { library, work: 65543 }).mode, 'table');
