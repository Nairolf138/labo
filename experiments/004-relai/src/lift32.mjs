// Lift an ordinary Relai packet to an unsigned 32-bit candidate.
import { readFileSync } from 'node:fs';
import { lift32 } from './wasm.mjs';

try {
  process.stdout.write(lift32(readFileSync(0)));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
