// Return the first Relai packet consistent with supplied observations.
import { readFileSync } from 'node:fs';
import { emit, importOperation, synthesize } from './synthesis.mjs';

const byte = value => Number.isInteger(value) && value >= 0 && value <= 255;
try {
  const paths = process.argv.slice(2);
  if (paths.length > 1) throw new Error('usage: node solve.mjs [fragment.relai] < task.json');
  const { examples, literals = [], budget = 4000 } = JSON.parse(readFileSync(0, 'utf8'));
  if (!Array.isArray(examples) || examples.length === 0 || !examples.every(row =>
    Array.isArray(row) && row.length === 3 && row.every(byte))) {
    throw new Error('expected nonempty examples of [x, y, output] bytes');
  }
  if (!Array.isArray(literals) || !literals.every(byte)) throw new Error('expected byte literals');
  if (!Number.isSafeInteger(budget) || budget <= 0) throw new Error('expected positive integer budget');
  const result = synthesize({
    samples: examples.map(([x, y]) => [x, y]), outputs: examples.map(row => row[2]),
    literals, budget, extra: paths.map(path => importOperation(readFileSync(path))),
  });
  if (!result.solution) throw new Error('no matching program found within the search budget');
  process.stdout.write(emit(result.solution));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
