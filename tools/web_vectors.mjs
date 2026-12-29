// The golden vectors of the device loop (spec/vectors/device_*) on n³ compiled to WebAssembly, through n3.js: the same given,
// the same out, byte for byte. The rest of the sets hold parts of n³ that a page never calls alone. And n3.js's readings of what it
// sees, why, changed and taught, against n3e.seen's.
//
//   node tools/web_vectors.mjs <a page's folder>           after tools/web_vectors.py; a page of a project with no C of its own
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { isDeepStrictEqual } from "node:util";

const root = new URL("../", import.meta.url), page = pathToFileURL(`${resolve(process.argv[2])}/`);
const { Device, changed, taught, why } = await import(new URL("n3.js", page));
const wasm = await WebAssembly.compile(readFileSync(new URL(readdirSync(page).find((name) => name.endsWith(".wasm")), page)));
const TYPES = { u1: Uint8Array, "<i4": Int32Array, "<u4": Uint32Array, "<u2": Uint16Array };
const TAUGHT = 1, REFERENCE = 2, COPY = 2;                               // n3e.conformance's bits
const PRESS = 1, LEARNT = 2, RESET = 4, FORGET = 8, TARGET = 1, SIDE = 2, WAS_TAUGHT = 2, REFERENCED = 4;       // n3.h's
const NOTHING = 255;                                                     // of done.bin: nothing was
const COMPARED = ["decisions", "taken", "acting", "views", "readers", "heartbeat", "local", "copy"];

function stored(folder) {
  const { files, settings } = JSON.parse(readFileSync(new URL("manifest.json", folder)));
  const leftOut = new Set(settings.empty);                               // files a set keeps empty, being long
  return Object.fromEntries(Object.entries(files).map(([name, { dtype, shape }]) => {
    const values = new TYPES[dtype](new Uint8Array(readFileSync(new URL(`${name}.bin`, folder))).buffer);
    const width = shape.slice(1).reduce((a, b) => a * b, 1);
    return [name, { leftOut: leftOut.has(name), rows: shape[0], row: (t) => values.subarray(t * width, (t + 1) * width), width }];
  }));
}

const bits = (taken, bit) => taken.reduce((all, took, k) => all | (took & bit ? 1 << k : 0), 0);
const slot = (messages, width) => {
  const bytes = messages.flatMap((message) => [...message]), out = new Uint8Array(width);
  out.set([bytes.length, ...bytes]);
  return out;
};

async function differing(name) {
  const folder = new URL(`spec/vectors/${name}/`, root), given = stored(folder);
  const names = JSON.parse(readFileSync(new URL(`out/web/vectors/${name}.json`, root)));
  const told = { wasm, bundle: readFileSync(new URL("device.n3b", folder)), names };
  const at = (what, t) => given[what]?.row(t) ?? [];
  const opened = async () => { const one = await Device.open(told); one.watch(); return one; };
  let device = await opened(), saves = 0, kept;
  const wrong = new Set(), compare = (what, t, got) => {
    if (!given[what].leftOut && !bytesOf(got).equals(bytesOf(given[what].row(t)))) wrong.add(what);
  };
  for (let t = 0; t < given.readings.rows; t++) {
    if (at("saves", t)[0]) {
      kept = { local: device.snapshot("local"), copy: device.snapshot("copy") };
      for (const scope of ["local", "copy"]) compare(scope, saves, kept[scope]);
      saves++;
    }
    const restarts = at("restarts", t)[0];
    if (restarts) {
      device = await opened();
      if (!device.load(restarts === COPY ? kept.copy : kept.local)) throw new Error(`${name}: a snapshot is refused`);
    }
    if (at("skipped", t)[0]) device.missed(at("skipped", t)[0]);
    names.feedback.forEach(({ name: source, kind }, k) => {
      if (given.presses.row(t)[k]) kind === "press" ? device.press(source) : device[kind](source, at("values", t)[k] ?? 0);
    });
    names.outputs.forEach(({ name: output }, k) => {
      if (at("calls", t)[k] & TAUGHT) device.taught(output);
      if (at("calls", t)[k] & REFERENCE) device.reference(output);
    });
    names.outputs.forEach(({ name: output, columns }, k) => {
      const done = at("done", t)[k], [instead, amount] = at("would", t).slice(2 * k, 2 * k + 2);
      if (done) device.done(output, done === NOTHING ? null : columns[done - 1]);
      if (instead) device.would(output, columns[instead - 1], amount);
    });
    names.rewards.forEach(({ name: reward }, k) => device.reward(reward, at("felt", t)[k]));
    let from = 0;
    device.tick(Object.fromEntries(names.inputs.map(({ name: input, shape }, k) => {
      if (shape === null) return [input, given.readings.row(t)[k]];
      const bytes = shape.reduce((a, b) => a * b);
      return [input, given.frames.row(t).subarray(from, from += bytes)];
    })));
    device.seen();                                                       // watched all along: it must change nothing
    const did = device.report(), sent = device.sent();
    compare("decisions", t, did.decisions);
    compare("views", t, did.views);
    compare("readers", t, did.readers);
    compare("acting", t, did.acting);
    compare("heartbeat", t, slot(did.beats ? sent.slice(-did.beats) : [], given.heartbeat.width));
    compare("taken", t, Uint16Array.of(bits(did.feedback, PRESS), bits(did.feedback, LEARNT), bits(did.feedback, RESET),
      bits(did.feedback, FORGET), bits(did.actingFeedback, TARGET), bits(did.actingFeedback, SIDE),
      bits(did.actingOutputs, WAS_TAUGHT), bits(did.actingOutputs, REFERENCED)));
  }
  if (saves !== given.local.rows) wrong.add("local");
  return [...wrong];
}

// What is no whole number is refused by n3.js, as by n3e, and nothing is lived: JavaScript would hand n³ a 0 for it, a sensor in the dark.
async function livedAsAnother(name) {
  const folder = new URL(`spec/vectors/${name}/`, root), names = JSON.parse(readFileSync(new URL(`out/web/vectors/${name}.json`, root)));
  const device = await Device.open({ wasm, bundle: readFileSync(new URL("device.n3b", folder)), names }), before = device.snapshot();
  const size = (shape) => shape.reduce((a, b) => a * b);
  const good = Object.fromEntries(names.inputs.map(({ name: input, shape }) => [input, shape === null ? 0 : new Uint8Array(size(shape))]));
  const tries = names.inputs.flatMap(({ name: input, shape }) => [0.5, NaN, null, "7", 2 ** 31].map((wrong) =>
    [`${input} of ${wrong}`, () => device.tick({ ...good, [input]: shape === null ? wrong : Array(size(shape)).fill(wrong) })]));
  for (const { name: reward } of names.rewards) tries.push([`${reward} of 0.5`, () => device.reward(reward, 0.5)]);
  for (const { name: source, kind } of names.feedback) {
    if (kind !== "press") tries.push([`${source} of 0.5`, () => device[kind](source, 0.5)]);
  }
  tries.push(["half a tick missed", () => device.missed(0.5)]);
  const taken = tries.filter(([, tried]) => { try { tried(); return true; } catch { return false; } }).map(([what]) => what);
  return bytesOf(device.snapshot()).equals(bytesOf(before)) ? taken : [...taken, "what it learnt"];
}

const bytesOf = (values) => Buffer.from(values.buffer, values.byteOffset, values.byteLength);
let failed = false;
const sets = readdirSync(new URL("spec/vectors/", root)).filter((name) => name.startsWith("device_")).sort();
for (const name of sets) {
  const wrong = [...await differing(name), ...await livedAsAnother(name)];
  failed ||= wrong.length > 0;
  console.log(`${name}: ${wrong.length ? wrong.join(", ") : "ok"}`);
}
const readings = JSON.parse(readFileSync(new URL("out/web/readings.json", root)));
const misread = readings.findIndex((read) => !isDeepStrictEqual(why(read.word.before), read.why) ||
  !isDeepStrictEqual(why(read.said), read.why_said) || !isDeepStrictEqual(taught(read.felt), read.taught) ||
  (read.changed !== null && !isDeepStrictEqual(changed(read.word), read.changed)));
failed ||= misread >= 0;
console.log(`why, changed and taught, on ${readings.length} weighings: ${misread < 0 ? "ok" : `they part at ${misread}`}`);
console.log(`compared: ${COMPARED.join(", ")}; not the callbacks' values, nor health's nightly and window reports, which n3.js does not give`);
process.exit(sets.length && !failed ? 0 : 1);
