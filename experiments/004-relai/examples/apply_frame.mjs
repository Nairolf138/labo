// Apply a compiled Relai filter to two equally sized grayscale byte planes.
import { readFileSync } from 'node:fs';

try {
  const paths = process.argv.slice(2);
  if (paths.length !== 3) throw new Error('usage: node apply_frame.mjs filter.wasm first.gray second.gray > result.gray');
  const [wasm, first, second] = paths.map(path => readFileSync(path));
  if (first.length !== second.length) throw new Error('frame lengths differ');
  const { instance } = await WebAssembly.instantiate(wasm);
  const output = Buffer.alloc(first.length);
  for (let i = 0; i < first.length; i++) output[i] = instance.exports.apply(first[i], second[i]);
  process.stdout.write(output);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
