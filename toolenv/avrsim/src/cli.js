// avrsim: the run environment's AVR simulator rig, from the command line.
//
//   avrsim --version
//   avrsim check --scenario s.json
//   avrsim run --elf firmware.elf --scenario s.json --out trace.jsonl
//   avrsim step --elf firmware.elf --setup setup.json
//
// `step` runs the Arduino Micro board a caller closes the loop around (step.js): after a header
// line, each line of inputs on standard input is one millisecond and is answered by one line on
// standard output; when the input ends, or the run's evidence does, a last line says what the
// run can stand behind. It writes no file. A line it refuses ends it with status 2.
//
// `run` writes the cycle-stamped trace to --out and the summary beside it (the same name with
// `.summary.json` for its `.jsonl`), and prints the summary. It reads its two inputs and writes
// those two files, nothing else, and needs no network. Exit status: 0 done, 2 an input or an
// argument refused (nothing written), 1 the rig failed. A status of 0 says the run finished and
// not that its evidence stands: the summary's `evidence_end` (the run's evidence stopped at that
// cycle), `timing_evaluable` and `behaviour_evaluable` decide, and `run` says on stderr when one
// of them is not clean.

import { createHash } from 'node:crypto';
import { closeSync, constants, fstatSync, openSync, readFileSync, readSync, writeSync } from 'node:fs';
import { performance } from 'node:perf_hooks';

import { ElfError, loadElf } from './elf.js';
import { MAX_SCENARIO_BYTES, ScenarioError, readScenario } from './scenario.js';

// The simulator itself (avr8js, the chip, the board) is loaded only by `run`: the version line
// and a scenario's check read no more than they need.
let RigError = class extends Error {};

export const RIG_VERSION = '0.5.0';
/** The longest line of a step's inputs. */
const MAX_STEP_LINE = 1 << 14;
const MAX_ELF_BYTES = 4 << 20;
const USAGE = `usage: avrsim --version
       avrsim check --scenario FILE
       avrsim run --elf FILE --scenario FILE --out TRACE.jsonl
       avrsim step --elf FILE --setup FILE`;

class UsageError extends Error {}

function avr8jsVersion() {
  const path = new URL('../node_modules/avr8js/package.json', import.meta.url);
  return JSON.parse(readFileSync(path, 'utf8')).version;
}

function versionLine() {
  return `avrsim ${RIG_VERSION} avr8js ${avr8jsVersion()} node ${process.versions.node}`;
}

function options(args, allowed) {
  const found = {};
  for (let i = 0; i < args.length; i += 2) {
    const name = args[i];
    if (!allowed.includes(name)) throw new UsageError(`unknown argument ${JSON.stringify(name)}`);
    if (name in found) throw new UsageError(`${name} is given twice`);
    if (i + 1 >= args.length || args[i + 1].startsWith('--')) throw new UsageError(`${name} needs a value`);
    found[name] = args[i + 1];
  }
  for (const name of allowed) if (!(name in found)) throw new UsageError(`${name} is required`);
  return found;
}

/** A regular file's bytes, read through no link and bounded. */
function readBounded(path, limit, what) {
  let fd;
  try {
    fd = openSync(path, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  } catch (error) {
    throw new UsageError(`the ${what} ${path} cannot be opened as a plain file (${error.code})`);
  }
  try {
    const info = fstatSync(fd);
    if (!info.isFile()) throw new UsageError(`the ${what} ${path} is not a regular file`);
    if (info.size > limit) throw new UsageError(`the ${what} ${path} is larger than ${limit} bytes`);
    const bytes = Buffer.alloc(info.size);
    let read = 0;
    while (read < info.size) {
      const n = readSync(fd, bytes, read, info.size - read, read);
      if (n === 0) break;
      read += n;
    }
    return bytes.subarray(0, read);
  } finally {
    closeSync(fd);
  }
}

/** Open a file to write, created or emptied, never through a link. */
function openOutput(path) {
  try {
    return openSync(path, constants.O_WRONLY | constants.O_CREAT | constants.O_TRUNC | (constants.O_NOFOLLOW ?? 0), 0o644);
  } catch (error) {
    throw new UsageError(`the output ${path} cannot be written (${error.code})`);
  }
}

function summaryPath(out) {
  return out.endsWith('.jsonl') ? `${out.slice(0, -'.jsonl'.length)}.summary.json` : `${out}.summary.json`;
}

const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');

async function run(args) {
  const given = options(args, ['--elf', '--scenario', '--out']);
  const elfBytes = readBounded(given['--elf'], MAX_ELF_BYTES, 'ELF file');
  const scenarioBytes = readBounded(given['--scenario'], MAX_SCENARIO_BYTES, 'scenario');
  const scenario = readScenario(scenarioBytes.toString('utf8'));
  const { BOARD, BOARD_VERSION } = await import('./board.js');
  const { EEPROM_BYTES, FLASH_BYTES } = await import('./mcu.js');
  const rigModule = await import('./rig.js');
  const { Rig, Trace } = rigModule;
  RigError = rigModule.RigError;
  const elf = loadElf(new Uint8Array(elfBytes), { flashBytes: FLASH_BYTES, eepromBytes: EEPROM_BYTES });
  const out = given['--out'];
  const summaryFile = summaryPath(out);
  if (summaryFile === given['--elf'] || out === given['--elf'] || out === given['--scenario'] || summaryFile === given['--scenario']) {
    throw new UsageError('an output would overwrite an input');
  }
  const identity = {
    rig: { avrsim: RIG_VERSION, avr8js: avr8jsVersion(), node: process.versions.node, board: BOARD, board_version: BOARD_VERSION },
    elf_sha256: sha256(elfBytes),
    scenario_sha256: sha256(scenarioBytes),
  };
  let traceFd = null;
  const trace = new Trace((text) => writeSync(traceFd, text), scenario.trace.max_lines);
  const rig = new Rig(elf, scenario, trace); // refuses a probe the ELF does not hold
  traceFd = openOutput(out);
  const started = performance.now();
  let summary;
  try {
    trace.header({ type: 'header', avrsim_trace: 1, ...identity, frequency_hz: 16_000_000 });
    summary = { avrsim_summary: 1, ...identity, ...rig.run() };
  } finally {
    closeSync(traceFd);
  }
  const text = `${JSON.stringify(summary, null, 2)}\n`;
  const summaryFd = openOutput(summaryFile);
  try {
    writeSync(summaryFd, text);
  } finally {
    closeSync(summaryFd);
  }
  const wall = (performance.now() - started) / 1000;
  process.stderr.write(`avrsim: ${summary.simulated_s.toFixed(3)} s of board time in ${wall.toFixed(1)} s\n`);
  const caveats = [
    summary.evidence_end && `the evidence ended at cycle ${summary.evidence_end.cycle} (${summary.evidence_end.cause})`,
    !summary.timing_evaluable && `timing is not evaluable (${summary.timing_not_evaluable_because.join(', ')})`,
    !summary.behaviour_evaluable && `values are not evaluable (${summary.behaviour_not_evaluable_because.join(', ')})`,
  ].filter(Boolean);
  if (caveats.length) process.stderr.write(`avrsim: not clean evidence: ${caveats.join('; ')}\n`);
  process.stdout.write(text);
}

/** Standard input line by line, read as it comes; null at its end. */
function lineReader(limit) {
  const chunk = Buffer.alloc(1 << 16);
  let held = Buffer.alloc(0);
  let ended = false;
  return () => {
    for (;;) {
      const at = held.indexOf(0x0a);
      if (at > limit || (at < 0 && held.length > limit)) throw new UsageError(`a line is longer than ${limit} bytes`);
      if (at >= 0) {
        const line = held.toString('utf8', 0, at);
        held = held.subarray(at + 1);
        return line;
      }
      if (ended) {
        if (held.length) throw new UsageError('the last line does not end');
        return null;
      }
      const n = readSync(0, chunk, 0, chunk.length, null);
      if (n === 0) ended = true;
      else held = Buffer.concat([held, chunk.subarray(0, n)]);
    }
  };
}

async function step(args) {
  const given = options(args, ['--elf', '--setup']);
  const { MAX_SETUP_BYTES, readSetup } = await import('./setup.js');
  const elfBytes = readBounded(given['--elf'], MAX_ELF_BYTES, 'ELF file');
  const setupBytes = readBounded(given['--setup'], MAX_SETUP_BYTES, 'setup');
  const setup = readSetup(setupBytes.toString('utf8'));
  const { EEPROM_BYTES, FLASH_BYTES } = await import('./mcu.js');
  ({ RigError } = await import('./rig.js'));
  const { STEP_BOARD, SteppedRig } = await import('./step.js');
  const elf = loadElf(new Uint8Array(elfBytes), { flashBytes: FLASH_BYTES, eepromBytes: EEPROM_BYTES });
  const rig = new SteppedRig(elf, setup);
  const say = (record) => writeSync(1, `${JSON.stringify(record)}\n`);
  say({
    type: 'header',
    rig: { avrsim: RIG_VERSION, avr8js: avr8jsVersion(), node: process.versions.node, ...STEP_BOARD },
    elf_sha256: sha256(elfBytes),
    setup_sha256: sha256(setupBytes),
    step_s: 0.001,
  });
  const next = lineReader(MAX_STEP_LINE);
  while (!rig.evidenceEnd) {
    const line = next();
    if (line === null) break;
    say({ type: 'step', ...rig.step(line) });
  }
  say({ type: 'end', ...rig.end() });
}

export async function main(argv) {
  try {
    if (argv.length === 1 && argv[0] === '--version') {
      process.stdout.write(`${versionLine()}\n`);
      return 0;
    }
    if (argv[0] === 'check') {
      const given = options(argv.slice(1), ['--scenario']);
      readScenario(readBounded(given['--scenario'], MAX_SCENARIO_BYTES, 'scenario').toString('utf8'));
      process.stdout.write('the scenario is one avrsim reads\n');
      return 0;
    }
    if (argv[0] === 'run') {
      await run(argv.slice(1));
      return 0;
    }
    if (argv[0] === 'step') {
      await step(argv.slice(1));
      return 0;
    }
    throw new UsageError(argv.length ? `unknown command ${JSON.stringify(argv[0])}` : 'no command');
  } catch (error) {
    if (error instanceof UsageError || error instanceof ScenarioError || error instanceof ElfError || error instanceof RigError) {
      process.stderr.write(`avrsim: ${error.message}\n${error instanceof UsageError ? `${USAGE}\n` : ''}`);
      return 2;
    }
    process.stderr.write(`avrsim: the rig failed: ${error?.stack ?? error}\n`);
    return 1;
  }
}

process.exitCode = await main(process.argv.slice(2));
