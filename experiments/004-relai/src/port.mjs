// Compile a 256×256 byte lookup table to an exhaustively checked Wasm module.
import { readFileSync, mkdirSync, renameSync, writeFileSync, rmSync, mkdtempSync } from 'node:fs';
import { basename, join } from 'node:path';
import { parseArgs } from 'node:util';
import { pathToFileURL } from 'node:url';
import { decode } from './receiver.mjs';
import { emit, importOperation, synthesize } from './synthesis.mjs';
import { packetModule, tableModule } from './wasm.mjs';

function compare(run, table) {
  for (let i = 0; i < table.length; i++) {
    if (run(i >> 8, i & 255) !== table[i]) return i;
  }
  return -1;
}

// Determine whether target(x,y) depends only on source(x,y). Each probe
// costs one paired table observation. Stop on the first contradictory pair.
function findPalette(source, target, budget) {
  const values = new Int16Array(256).fill(-1);
  let probes = 0;
  function observe(i) {
    probes++;
    const index = source[i];
    if (values[index] === -1) values[index] = target[i];
    return values[index] === target[i];
  }
  // Reject common conflicts before scanning the full table in row order.
  for (const i of [0, 255, 65280, 65535, 32768, 128, 32767, 65407]) {
    if (probes >= budget || !observe(i)) return { probes };
  }
  for (let i = 0; i < 65536; i++) {
    if (probes >= budget || !observe(i)) return { probes };
  }
  return { probes, palette: Uint8Array.from(values, v => Math.max(0, v)) };
}

export function port(table, { work = 250000, literals = [0, 1, 255], library = [], strategy = 'palette' } = {}) {
  if (!(table instanceof Uint8Array) || table.length !== 65536) throw new Error('expected exactly 65536 bytes, indexed by 256*x+y');
  if (!Number.isSafeInteger(work) || work < 0) throw new Error('work must be a nonnegative integer');
  if (!Array.isArray(literals) || !literals.every(n => Number.isInteger(n) && n >= 0 && n <= 255)) {
    throw new Error('literals must be unsigned bytes');
  }
  if (!['plain', 'operators', 'palette'].includes(strategy)) throw new Error('unknown reuse strategy');
  const extra = strategy === 'operators' ? library.map(entry => importOperation(entry.packet)) : [];
  const samples = [[0, 0], [0, 255], [255, 0], [255, 255], [43, 127], [173, 65]];
  const stats = { search: 0, candidates: 0, probes: 0, referenceChecks: 0, counterexamples: [], wasmChecks: 0 };
  let packet = null;
  let palette = null;
  if (strategy === 'palette') {
    for (const entry of library) {
      const match = findPalette(entry.table, table, work - stats.probes);
      stats.probes += match.probes;
      if (match.palette) {
        packet = entry.packet;
        palette = match.palette;
        break;
      }
    }
  }
  while (!packet && stats.search + stats.probes < work) {
    const result = synthesize({
      samples, outputs: samples.map(([x, y]) => table[256 * x + y]), literals,
      workLimit: work - stats.search - stats.probes, budget: Infinity, extra,
    });
    stats.search += result.instructions;
    stats.candidates += result.candidates;
    if (!result.solution) break;
    let candidate;
    try {
      candidate = emit(result.solution);
    } catch (error) {
      if (!(error instanceof RangeError)) throw error;
      break;
    }
    const mismatch = compare(decode(candidate), table);
    stats.referenceChecks += mismatch < 0 ? 65536 : mismatch + 1;
    if (mismatch < 0) {
      packet = candidate;
      break;
    }
    const pair = [mismatch >> 8, mismatch & 255];
    stats.counterexamples.push(pair);
    samples.push(pair);
  }

  const bytes = packet ? packetModule(packet, palette) : tableModule(table);
  const { apply } = new WebAssembly.Instance(new WebAssembly.Module(bytes)).exports;
  const mismatch = compare(apply, table);
  if (mismatch >= 0) throw new Error(`Wasm verification failed at (${mismatch >> 8}, ${mismatch & 255})`);
  stats.wasmChecks = 65536;
  const mode = palette ? 'palette' : packet ? 'program' : 'table';
  return { bytes, packet: mode === 'program' ? packet : null, mode, stats };
}

function integer(text) {
  if (!/^\d+$/.test(text) || !Number.isSafeInteger(Number(text))) throw new Error('expected a nonnegative integer');
  return Number(text);
}

function main() {
  const { values, positionals } = parseArgs({
    options: {
      out: { type: 'string' }, work: { type: 'string', default: '250000' },
      'total-work': { type: 'string' }, strategy: { type: 'string', default: 'palette' },
      literal: { type: 'string', multiple: true },
    }, allowPositionals: true,
  });
  if (!values.out || !positionals.length) throw new Error('usage: node src/port.mjs --out DIR [--strategy plain|operators|palette] [--work N] [--total-work N] [--literal BYTE] FILE.lut ...');
  const limit = integer(values.work);
  let remaining = values['total-work'] === undefined ? Infinity : integer(values['total-work']);
  const literals = [...new Set([0, 1, 255, ...(values.literal ?? []).map(integer)])];
  const names = positionals.map(path => basename(path, '.lut') + '.wasm');
  if (!positionals.every(path => path.endsWith('.lut')) || new Set(names).size !== names.length) {
    throw new Error('expected .lut files with distinct basenames');
  }
  mkdirSync(values.out, { recursive: true });
  const staging = mkdtempSync(join(values.out, '.relai-'));
  const library = [];
  try {
    for (const [i, path] of positionals.entries()) {
      const table = readFileSync(path);
      const result = port(table, { work: Math.min(remaining, limit), literals, library, strategy: values.strategy });
      remaining -= result.stats.search + result.stats.probes;
      const { packet, bytes } = result;
      writeFileSync(join(staging, names[i]), bytes);
      renameSync(join(staging, names[i]), join(values.out, names[i]));
      console.log(JSON.stringify({
        file: names[i], mode: result.mode, bytes: bytes.length,
        fragmentsAvailable: library.length, ...result.stats,
      }));
      // A compound solution becomes available only after exact Wasm verification.
      if (values.strategy !== 'plain' && result.mode === 'program' && packet.length >= 7 &&
          !library.some(entry => Buffer.from(entry.packet).equals(packet))) {
        library.push({ packet, table });
      }
    }
  } finally {
    rmSync(staging, { recursive: true, force: true });
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    main();
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
