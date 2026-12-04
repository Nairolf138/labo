import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { decode } from './src/receiver.mjs';
import { emit, importOperation, mine, screen, synthesize } from './src/synthesis.mjs';

const gap = (x, y) => Math.abs(x - y);
const training = [
  ['plafond', 83, (x, y, k) => Math.min(gap(x, y), k)],
  ['plancher', 83, (x, y, k) => Math.max(gap(x, y), k)],
  ['excès', 83, (x, y, k) => Math.max(0, gap(x, y) - k)],
];
const related = [
  ['dépassement', 31, (x, y, k) => Number(gap(x, y) > k)],
  ['marge', 47, (x, y, k) => Math.max(0, k - gap(x, y))],
  ['écart ou x', 0, (x, y) => Math.max(x, gap(x, y))],
  ['écart relatif à x', 0, (x, y) => gap(gap(x, y), x)],
];
const unrelated = [
  ['ordre', 0, (x, y) => Number(y > x)],
  ['minimum plafonné', 31, (x, y, k) => Math.min(x, y, k)],
  ['excès orienté', 47, (x, y, k) => Math.max(0, x - Math.max(y, k))],
  ['maximum à seuil', 31, (x, y, k) => Number(Math.max(x, y) > k)],
];

// A second corpus samples arbitrary graphs from the original primitives.
// Filter on input dependence and diversity, independently of solver outcomes.
function generatedTasks(generatorSeed) {
  let state = generatorSeed;
  function pick(n) {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return Math.floor((state / 2 ** 32) * n);
  }
  const ops = [(a, b) => Math.max(0, a - b), Math.min, Math.max, (a, b) => Number(a > b)];
  const axis = [0, 1, 23, 72, 131, 255];
  const signatures = new Set();
  const tasks = [];
  for (let trial = 0; tasks.length < 32 && trial < 10000; trial++) {
    const k = [7, 19, 37, 71][pick(4)];
    const nodes = [];
    const size = 3 + pick(4);
    for (let i = 0; i < size; i++) {
      // Grow a connected chain. Each new node may also reuse earlier results.
      const last = i === 0 ? pick(3) : i + 2;
      const other = pick(i + 3);
      const operands = pick(2) ? [last, other] : [other, last];
      nodes.push([ops[pick(ops.length)], ...operands]);
    }
    const rule = (x, y) => {
      const values = [x, y, k];
      for (const [op, a, b] of nodes) values.push(op(values[a], values[b]));
      return values.at(-1);
    };
    const grid = axis.map(x => axis.map(y => rule(x, y)));
    const variesX = grid.some(row => row.some((value, j) => value !== grid[0][j]));
    const variesY = grid.some(row => row.some(value => value !== row[0]));
    const signature = grid.flat().join(',');
    if (variesX && variesY && !signatures.has(signature)) {
      signatures.add(signature);
      tasks.push([`g${tasks.length + 1}`, k, rule]);
    }
  }
  if (tasks.length !== 32) throw new Error('incomplete generated corpus');
  return tasks;
}

function samplePairs(seed, k) {
  // Common edge cases plus reproducible measurements independent of the oracle.
  const axis = [...new Set([0, 1, k, Math.min(255, k + 1), 128, 254, 255])];
  const pairs = axis.flatMap(x => axis.map(y => [x, y]));
  function byte() {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed >>> 24;
  }
  for (let i = 0; i < 32; i++) pairs.push([byte(), byte()]);
  return pairs;
}

export function certify(packet, oracle) {
  const run = decode(packet);
  for (let x = 0; x < 256; x++) {
    for (let y = 0; y < 256; y++) {
      if (run(x, y) !== oracle(x, y)) return [x, y];
    }
  }
  return null;
}

function attempt(task, seed, budget, extra, workUnits = Infinity, selective = false) {
  const [name, k, rule] = task;
  const samples = samplePairs(seed, k);
  const oracle = (x, y) => rule(x, y, k);
  const outputs = samples.map(pair => oracle(...pair));
  const gate = selective ? screen(extra[0], samples, outputs) : null;
  const screeningCost = gate?.instructions ?? 0;
  const result = synthesize({
    samples, outputs, literals: [k], extra: gate && !gate.accept ? [] : extra,
    budget, workLimit: workUnits * samples.length - screeningCost,
  });
  const { solution, candidates, instructions } = result;
  let status = 'budget';
  let counterexample = null;
  if (solution) {
    try {
      counterexample = certify(emit(solution), oracle);
      status = counterexample ? 'counterexample' : 'exact';
    } catch (error) {
      if (!(error instanceof RangeError)) throw error;
      status = 'oversized';
    }
  }
  const row = { name, status, candidates, instructions: instructions + screeningCost, gate, counterexample };
  return { solution, row };
}

function teach(seed) {
  const trials = training.map(task => attempt(task, seed, 30000, []));
  const learned = mine(trials.filter(t => t.row.status === 'exact').map(t => t.solution));
  if (!learned) throw new Error('no repeated fragment in certified training programs');
  return { learned, trials };
}

function evaluate(seed, packets, workUnits = Infinity, selective = false) {
  const extra = packets.map(importOperation);
  return [...related, ...unrelated].map((task, i) => ({
    group: i < related.length ? 'apparentée' : 'témoin',
    ...attempt(task, seed, 4000, extra, workUnits, selective).row,
  }));
}

// A same-length, useful but unrelated packet: max(0, min(x, 83) - y).
const placebo = Uint8Array.of(1, 0, 83, 0, 2, 0, 2, 1, 3, 1);

function benchmark() {
  const runs = [];
  for (const seed of [17, 43, 101]) {
    const { learned, trials } = teach(seed);
    const conditions = [
      ['sans transfert', []],
      ['fragment appris', [learned.packet]],
      ['fragment témoin', [placebo]],
      ['fragment sélectif', [learned.packet], true],
      ['solutions entières', trials.filter(t => t.row.status === 'exact').map(t => emit(t.solution))],
    ];
    runs.push({
      seed, training: trials.map(t => t.row), packet: Buffer.from(learned.packet).toString('hex'),
      support: learned.tasks,
      evaluations: conditions.flatMap(([condition, packets, selective]) =>
        [['candidats', Infinity], ['opérations', 4000]].map(([limit, units]) => ({
          condition, limit, bytes: packets.reduce((total, p) => total + p.length, 0),
          tasks: evaluate(seed, packets, units, selective),
        }))),
    });
  }
  const packet = Buffer.from(runs[0].packet, 'hex');
  const op = importOperation(packet);
  const generated = [2026, 7817].map(generatorSeed => {
    const tasks = generatedTasks(generatorSeed);
    const conditions = [
      ['sans transfert', [], false], ['fragment appris', [op], false], ['fragment sélectif', [op], true],
    ];
    const evaluations = conditions.map(([condition, extra, selective]) => ({
      condition, tasks: tasks.map(task => attempt(task, 17, 4000, extra, 4000, selective).row),
    }));
    return { generatorSeed, evaluations };
  });
  return { runs, generated };
}

function summarize({ runs, generated }) {
  const rows = [];
  function add(group, condition, tasks) {
    rows.push({
      lot: group, condition,
      exacts: tasks.filter(task => task.status === 'exact').length,
      essais: tasks.length, opérations: tasks.reduce((n, task) => n + task.instructions, 0),
    });
  }
  // The detailed report includes each paired repeat and both budget policies.
  for (const e of runs[0].evaluations.filter(e => e.limit === 'opérations')) {
    for (const group of ['apparentée', 'témoin']) {
      add(group, e.condition, e.tasks.filter(t => t.group === group));
    }
  }
  for (const corpus of generated) {
    for (const e of corpus.evaluations) add(corpus.generatorSeed, e.condition, e.tasks);
  }
  console.table(rows);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    switch (process.argv[2] ?? 'bench') {
      case 'learn': process.stdout.write(teach(17).learned.packet); break;
      case 'receive': console.log(JSON.stringify(evaluate(17, [readFileSync(0)]), null, 2)); break;
      case 'bench': {
        const report = benchmark();
        if (process.argv[3] === '--json') console.log(JSON.stringify(report, null, 2));
        else summarize(report);
        break;
      }
      default: throw new Error('usage: node transfer.mjs [learn|receive|bench]');
    }
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
