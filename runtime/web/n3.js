// An n³ device in a page: the same C a board runs, compiled to WebAssembly (web/compile.sh), and the bundle and names that
// `n3 build --web` wrote beside it. Everything is asked by the names in the project's n3.toml. Experimental.
//
//   import { Device } from "./n3.js";
//   const board = await Device.from("board");              // board.wasm, board.n3b and board.json, beside the page
//   board.tick({ light: 812 });                            // { lamp: "on" }
//   board.press("button");                                 // "wrong", taken at the next tick
//   board.tick({ light: 812 });                            // { lamp: "off" }
//   board.seen().outputs.lamp.weighed;                     // what everything weighed in that
//   why(board.seen().outputs.lamp);                        // and what weighed most, against the class it nearly was
//
// One module, no other file of its own, no calls out: it computes where it is opened, a page, a worker or Node.
const NONE = 255;                                            // N3_NO_DECISION
const TICKED = ["night", "nViews", "nReaders", "nOutputs", "nFeedback", "nFrames", "feedback", "decisions", "views", "readers",
  "frames", "frameLen", "actingFeedback", "actingOutputs", "acting", "nBeats"];         // n3_web.c's `ticked`, in its order
const VIEW_REPORT = 32, READER_REPORT = 20, ACTING_REPORT = 8;   // the bytes of n3.h's records
const TOOK_PRESS = 1, TOOK_LEARNT = 2;
const SCOPES = { copy: 0, local: 1 };
const WHY = { "-1": "a damaged bundle or snapshot, or another's", "-2": "beyond what this n³ reads", "-3": "a name it does not have",
  "-4": "too little memory", "-5": "a malformed message", "-7": "a value out of range, or of another kind",
  "-8": "not at this moment", "-9": "an intake's C gave a unit out of range" };
const KEPT = { u8: Uint8Array, i8: Int8Array, u16: Uint16Array, i16: Int16Array, u32: Uint32Array, i32: Int32Array,
  u64: BigUint64Array, i64: BigInt64Array };

export class Device {
  // `base`: where the three files are, without their endings.
  static async from(base) {
    const [wasm, bundle, names] = await Promise.all(["wasm", "n3b", "json"].map(async (ending) => {
      const got = await fetch(`${base}.${ending}`);
      if (!got.ok) throw new Error(`${base}.${ending}: ${got.status}`);
      return ending === "json" ? got.json() : got.arrayBuffer();
    }));
    return Device.open({ wasm, bundle, names });
  }

  // The same from what the files hold; `wasm` may be a WebAssembly.Module, so that several devices share one.
  static async open({ wasm, bundle, names }) {
    const module = wasm instanceof WebAssembly.Module ? wasm : await WebAssembly.compile(wasm);
    return new Device((await WebAssembly.instantiate(module, {})).exports, new Uint8Array(bundle), names);
  }

  #c; #names; #inputs; #bundle; #block; #blockBytes; #scratch; #device; #ticked; #kept; #keptBytes = 0; #heard; #weighed; #told = new Map();
  #watched = new Map();                                      // by "word" or "reward" and its name, where what it changes is kept

  constructor(calls, bundle, names) {
    if (names.format !== 1) throw new Error(`the names are of format ${names.format}, and this n3.js reads 1`);
    this.#c = calls;
    this.#names = names;
    this.#scratch = this.#room(64);
    this.#ticked = calls.ticked();
    this.#bundle = { at: this.#room(bundle.length), bytes: bundle.length };
    this.#bytes().set(bundle, this.#bundle.at);
    this.#accepted("the bundle", calls.n3_device_needs(this.#bundle.at, bundle.length, calls.n3_cores.value, this.#scratch, 0));
    this.#blockBytes = this.#word(this.#scratch);
    this.#block = this.#room(this.#blockBytes);
    this.#inputs = names.inputs.map(({ name, shape }) => {
      const bytes = shape ? shape.reduce((a, b) => a * b) : 4;
      return { name, frame: shape !== null, bytes, at: this.#room(bytes), called: this.#text(name) };
    });
    this.#heard = this.#room(256);
    const values = names.outputs.map(({ columns, hears }) => columns.length * (1 + units(hears)));
    this.#weighed = this.#room(8 * Math.max(0, ...values));
    this.restart();
  }

  get names() { return this.#names; }

  // As its bundle has it: nothing learnt, nothing met.
  restart() {
    const c = this.#c;
    this.#accepted("the bundle", c.n3_device_open(this.#block, this.#blockBytes, this.#bundle.at, this.#bundle.bytes,
      c.n3_cores.value, this.#scratch, 0));
    this.#device = this.#word(this.#scratch);
    for (const { name, frame, at, called } of this.#inputs) {
      this.#accepted(`the input ${name}`, (frame ? c.frame : c.reading)(this.#device, called, at));
    }
    for (const lent of this.#watched) this.#lend(...lent);
  }

  // Whether the next tick reads this input, or its sensor has nothing new by then (spec/arithmetic.md, 16j).
  willRead(input) {
    const place = this.#names.inputs.findIndex(({ name }) => name === input);
    if (place < 0) throw new Error(`the device has no input ${input}`);
    return this.#reads(place);
  }

  // One tick on what the inputs it reads give, a whole number or a frame's bytes: what each output does, a class by its name, null
  // while it heard nothing usable, or an acting output's value. What is no whole number, a sensor that gave nothing, is refused
  // before the device lives it.
  tick(inputs) {
    for (const [place, { name, frame, bytes, at }] of this.#inputs.entries()) {
      if (!this.#reads(place)) continue;
      const read = inputs[name];
      if (read === undefined) throw new Error(`the tick has no ${name}`);
      if (!frame) this.#data().setInt32(at, wholeNumber(read, name), true);
      else if (read.length === bytes) this.#bytes().set(frameBytes(read, name), at);
      else throw new Error(`${name} is ${bytes} bytes, not ${read.length}`);
    }
    this.#accepted("the tick", this.#c.tick(this.#device));
    const { decisions, acting } = this.#did(), data = this.#data();
    return byName(this.#names.outputs, (output, k) => output.acts ? data.getInt32(acting + ACTING_REPORT * k, true)
      : className(output.columns, data.getUint8(decisions + k)));
  }

  #reads(place) { return this.#accepted("an input", this.#c.n3_device_will_read(this.#device, place)) === 1; }

  // --- what a person says, taken at the next tick, by the feedback source's name ---

  press(source) { this.#say("a press", this.#c.n3_device_press, source); }
  target(source, value) { this.#say("a target", this.#c.n3_device_target, source, wholeNumber(value, source)); }
  side(source, side) { this.#say("a side", this.#c.n3_device_side, source, wholeNumber(side, source)); }
  reset(source, day) { this.#say("a reset", this.#c.n3_device_reset, source, wholeNumber(day, source, 0, 2 ** 32 - 1)); }
  forget(source) { this.#say("a forget", this.#c.n3_device_forget, source); }

  // --- what it did and felt, for the critic of a reward ---

  did(act, toward = 0) { this.#accepted(`the act ${act}`, this.#c.n3_device_did(this.#device, this.#handle(this.#c.n3_device_act_index, act), wholeNumber(toward, act))); }
  reward(reward, felt) {
    this.#accepted(`the reward ${reward}`, this.#c.n3_device_reward(this.#device, this.#handle(this.#c.n3_device_reward_index, reward), wholeNumber(felt, reward)));
  }

  // Of an output that decides and has a reward (16n), by its classes' names: what became of its last decision, the class that was
  // done in its place, or null for nothing, as it was busy with what it chose before; and what another would have brought in all.
  done(output, instead = null) {
    const { place, columns } = this.#output(output);
    this.#accepted(`what ${output} did`, this.#c.n3_device_done(this.#device, place, instead === null ? NONE : classPlace(columns, instead)));
  }
  would(output, instead, amount) {
    const { place, columns } = this.#output(output);
    this.#accepted(`what ${instead} would have brought`, this.#c.n3_device_would(this.#device, place, classPlace(columns, instead), wholeNumber(amount, instead)));
  }

  // --- an output that acts ---

  taught(output) { this.#accepted(`the end of ${output}'s teaching`, this.#c.n3_device_taught(this.#device, this.#text(output))); }
  reference(output, input) {
    const call = input === undefined ? this.#c.n3_device_reference(this.#device, this.#text(output))
      : this.#c.n3_device_reference_input(this.#device, ...this.#texts(output, input));
    this.#accepted(`a reference of ${output}`, call);
  }

  // --- time, other devices, and what it learnt ---

  missed(ticks) { this.#accepted("ticks missed", this.#c.n3_device_missed(this.#device, wholeNumber(ticks, "ticks missed", 0, 2 ** 32 - 1))); }

  // What it sent at its last tick, each message's bytes, and what another device of the project sent; false when nobody here hears it.
  sent() {
    const { nFrames, frames, frameLen } = this.#did();
    return Array.from({ length: nFrames }, (_, k) => this.#copy(this.#word(frames + 4 * k), this.#word(frameLen + 4 * k)));
  }

  hear(message) {
    if (message.length > 256) throw new Error("a message is at most 256 bytes");
    this.#bytes().set(message, this.#heard);
    const status = this.#c.n3_device_hear(this.#device, this.#heard, message.length);
    return status !== -6 && this.#accepted("a message", status) === 0;
  }

  // What it learnt, as bytes that `load` takes back: "local" to go on after a restart, "copy" for another unit.
  snapshot(scope = "local") {
    if (!(scope in SCOPES)) throw new Error(`a snapshot is "local" or "copy", not ${scope}`);
    const write = (at, bytes) => this.#accepted("a snapshot", this.#c.n3_device_snapshot(this.#device, SCOPES[scope], at, bytes, this.#scratch));
    write(0, 0);
    const bytes = this.#word(this.#scratch), at = this.#keeping(bytes);
    write(at, bytes);
    return this.#copy(at, bytes);
  }

  // False, and nothing changed, for one that is damaged or another bundle's.
  load(snapshot) {
    const at = this.#keeping(snapshot.length);
    this.#bytes().set(snapshot, at);
    return this.#c.n3_device_load(this.#device, at, snapshot.length, 0) === 0;
  }

  // --- seen from inside (spec/arithmetic.md, 16m) ---

  // Of the last tick, by name, in whole numbers (a BigInt beyond 2^53):
  //   views.<view>      looked: whether its input was read; gives.<name>: its units; keeps.<name>: what its core keeps
  //   outputs.<output>  columns, its classes in order; decided; weighed.<view>.<name>[unit][column], always.<column>, sums.<column>
  //   words.<source>    a press: took, learnt; ago, in ticks; was and named, classes or null; and once `watch` was called, before
  //                     and after: what its moment weighed, as an output's, null when it took none about a moment
  //   rewards.<reward>  of an output that decides: judged, how many moments were; of the last, ago, felt, chosen, a class or null, and
  //                     worth, what that was thought to be there before and after, 65,536 a unit of reward; and, watched, before and
  //                     after, as a word's. Such an output's `said`: weighed, always and sums of what people said alone
  // It only reads: a device watched does what one never watched does.
  seen() {
    const { views, outputs, feedback, rewards } = this.#names;
    return {
      views: byName(views, (view, k) => this.#seenView(view, k)),
      outputs: byName(outputs, (output, k) => this.#seenOutput(output, k)),
      words: byName(feedback.filter(({ kind }) => kind === "press"), (source) => this.#seenWord(source)),
      rewards: Object.fromEntries(rewards.flatMap((reward, k) => (this.#output(reward.output).acts ? [] : [[reward.name, this.#seenReward(reward, k)]]))),
    };
  }

  // From now on, what each press changes, and each reward of an output that decides, is kept too, for `seen`.
  watch() {
    const { feedback, rewards } = this.#names, c = this.#c;
    for (const { name, kind, output } of feedback) {
      if (kind === "press") this.#keep(`word ${name}`, c.n3_device_watch_word, this.#handle(c.n3_device_feedback, name), output);
    }
    for (const [k, { name, output }] of rewards.entries()) {
      if (!this.#output(output).acts) this.#keep(`reward ${name}`, c.n3_device_watch_reward, k, output);
    }
  }

  #keep(name, call, place, output) {
    if (this.#watched.has(name)) return;
    const { columns, hears } = this.#output(output), values = 2 * columns.length * (1 + units(hears));
    this.#watched.set(name, { call, place, at: this.#room(8 * values), values });
    this.#lend(name, this.#watched.get(name));
  }

  #lend(name, { call, place, at, values }) { this.#accepted(`to watch ${name}`, call(this.#device, place, at, values)); }

  // The last tick's report as n3.h lays it out, for tests and tools.
  report() {
    const t = this.#did();
    return { night: t.night === 1, beats: t.nBeats,
      decisions: this.#copy(t.decisions, t.nOutputs), feedback: this.#copy(t.feedback, t.nFeedback),
      views: this.#copy(t.views, VIEW_REPORT * t.nViews), readers: this.#copy(t.readers, READER_REPORT * t.nReaders),
      actingFeedback: this.#copy(t.actingFeedback, t.nFeedback), actingOutputs: this.#copy(t.actingOutputs, t.nOutputs),
      acting: this.#copy(t.acting, ACTING_REPORT * t.nOutputs) };
  }

  #seenView({ gives, keeps }, place) {
    this.#accepted("a look", this.#c.n3_device_seen_view(this.#device, place, this.#scratch));
    const unitsAt = this.#word(this.#scratch), keepsAt = this.#word(this.#scratch + 4), memory = this.#c.memory.buffer;
    const looked = this.#data().getUint8(this.#scratch + 14) === 1;
    return { looked, gives: split(gives, inTurn(new Int32Array(memory, unitsAt, units([{ gives }])))),
      keeps: byName(keeps, ({ at, count, type }) => {
        const bytes = memory.slice(keepsAt + at, keepsAt + at + count * KEPT[type].BYTES_PER_ELEMENT);
        return Array.from(new KEPT[type](bytes), whole);                       // a copy: the state's place is not aligned
      }) };
  }

  #seenOutput(output, place) {
    const values = output.columns.length * (1 + units(output.hears));
    this.#accepted("a look", this.#c.n3_device_seen_output(this.#device, place, this.#scratch, this.#weighed, values));
    const seen = { ...this.#weighing(output, this.#weighed), decided: className(output.columns, this.#data().getUint8(this.#scratch + 3)) };
    if (output.acts || !this.#names.rewards.some(({ output: judged }) => judged === output.name)) return seen;
    this.#accepted("a look", this.#c.n3_device_seen_output_said(this.#device, place, this.#weighed, values));
    return { ...seen, said: this.#weighings(output, this.#weighed) };
  }

  // What lies at `at`, by name; `decided`: the first of the largest sum.
  #weighing(output, at) {
    const weighings = this.#weighings(output, at);
    return { columns: output.columns, decided: firstLargest(output.columns, weighings.sums), ...weighings };
  }

  // A row a feature, and one for what always weighs.
  #weighings({ columns, hears }, at) {
    const width = columns.length, rows = units(hears) + 1, all = new BigInt64Array(this.#c.memory.buffer, at, rows * width);
    const row = (j) => Array.from(all.subarray(j * width, (j + 1) * width), whole);
    const sums = labelled(columns, columns.map((_, c) => whole(all.reduce((sum, weighed, k) => (k % width === c ? sum + weighed : sum), 0n))));
    let j = 0;
    return { weighed: Object.fromEntries(hears.map((group) => [group.views.join("+"), split(group.gives, () => row(j++))])),
      always: labelled(columns, row(rows - 1)), sums };
  }

  #seenWord({ name, output: about }) {
    const output = this.#output(about), { columns } = output;
    this.#accepted("a look", this.#c.n3_device_seen_word(this.#device, this.#handle(this.#c.n3_device_feedback, name), this.#scratch));
    const [took, ago, was, named] = this.#copy(this.#scratch, 4);
    const word = { took: (took & TOOK_PRESS) !== 0, learnt: (took & TOOK_LEARNT) !== 0, ago, was: className(columns, was),
      named: className(columns, named) };
    return { ...word, ...this.#change(`word ${name}`, output, was !== NONE) };
  }

  #seenReward({ name, output: about }, place) {
    const output = this.#output(about), at = this.#scratch;
    this.#accepted("a look", this.#c.n3_device_seen_reward(this.#device, place, at));
    const data = this.#data(), judged = data.getUint8(at + 25);
    return { judged, ago: data.getUint32(at, true), felt: data.getInt32(at + 4, true), chosen: className(output.columns, data.getUint8(at + 24)),
      worth: [8, 16].map((from) => whole(data.getBigInt64(at + from, true))), ...this.#change(`reward ${name}`, output, judged > 0) };
  }

  // The moment that was watched under `name`, before what changed it and after; nothing where nobody watches.
  #change(name, output, happened) {
    if (!this.#watched.has(name)) return {};
    const { at, values } = this.#watched.get(name), read = (from) => (happened ? this.#weighing(output, from) : null);
    return { before: read(at), after: read(at + 4 * values) };
  }

  #output(name) {
    const place = this.#names.outputs.findIndex((output) => output.name === name);
    if (place < 0) throw new Error(`the device has no output ${name}`);
    return { ...this.#names.outputs[place], place };
  }

  // --- memory ---

  #did() { return Object.fromEntries(TICKED.map((name, k) => [name, this.#word(this.#ticked + 4 * k)])); }
  #data() { return new DataView(this.#c.memory.buffer); }
  #bytes() { return new Uint8Array(this.#c.memory.buffer); }
  #word(at) { return this.#data().getUint32(at, true); }
  #copy(at, bytes) { return this.#bytes().slice(at, at + bytes); }

  #room(bytes) {
    const at = this.#c.room(bytes);
    if (at === 0) throw new Error(`the browser gives no ${bytes} bytes more`);
    return at;
  }

  // A place for a snapshot, kept from one to the next.
  #keeping(bytes) {
    if (bytes > this.#keptBytes) [this.#kept, this.#keptBytes] = [this.#room(bytes), bytes];
    return this.#kept;
  }

  #texts(...texts) {
    return texts.map((text) => {
      if (!this.#told.has(text)) this.#told.set(text, this.#written(text));
      return this.#told.get(text);
    });
  }

  #text(text) { return this.#texts(text)[0]; }

  #written(text) {
    const bytes = new TextEncoder().encode(`${text}\0`), at = this.#room(bytes.length);
    this.#bytes().set(bytes, at);
    return at;
  }

  #handle(find, name) { return this.#accepted(name, find(this.#device, this.#text(name))); }

  #say(what, call, source, ...told) {
    this.#accepted(`${what} from ${source}`, call(this.#device, this.#handle(this.#c.n3_device_feedback, source), ...told));
  }

  #accepted(what, status) {
    if (status < 0) throw new Error(`n³ refuses ${what}: ${WHY[status] ?? status}`);
    return status;
  }
}

// --- three readings of what `seen` gives (spec/arithmetic.md, 16m), as n3e.seen has them ------------------------------------------

export const SURE = 2 ** 22;                                 // the lead a lesson aims to give the class it names (16e)

// Of an output: what weighed most in what it decided; null when it decided nothing.
//   over     the class it nearly was, null for an output that acts
//   by       how far ahead of it, always how much of that is there on any moment
//   parts    the one that weighed most first: view, name; by, for what was decided when above 0, unit by unit in units; and
//            without, what it would have been had that read as it usually does
//   said     where a reward says what its classes are worth: how much of by people said, the rest being what it felt; said_always,
//            of always; and in each part, of its own
export function why(weighing) {
  const { columns, decided, always, sums, said } = weighing;
  if (decided === null) return null;
  const over = firstLargest(columns.filter((column) => column !== decided), sums);
  const saidRows = said && namedRows({ columns, ...said });
  const parts = namedRows(weighing).map(({ view, name, rows }, k) => {
    const left = labelled(columns, columns.map((column) => less(sums[column], total(rows.map((row) => row[column])))));
    const towards = rows.map((row) => lead(decided, over, row));
    const told = { view, name, by: total(towards), units: towards, without: over === null ? left[decided] : firstLargest(columns, left) };
    return said ? { ...told, said: total(saidRows[k].rows.map((row) => lead(decided, over, row))) } : told;
  });
  const told = { decided, over, by: lead(decided, over, sums), always: lead(decided, over, always), parts: parts.sort(most(({ by }) => by)) };
  return said ? { ...told, said: lead(decided, over, said.sums), said_always: lead(decided, over, said.always) } : told;
}

// Of a word, on a device told to `watch` before it: how far the class it named is ahead of the one it was, at its moment, before the
// word and after; `always` and each of `parts`, the one that moved most first, the same way. Null for a word about no moment.
export function changed({ was, named, before, after }) {
  if (before === undefined) throw new Error("what a word changed is kept by a device told to watch() before the word");
  if (before === null) return null;
  const over = was === named ? why(before).over : was, then = namedRows(after);
  const parts = namedRows(before).map(({ view, name, rows }, k) => {
    const moved = [rows, then[k].rows].map((when) => when.map((row) => lead(named, over, row)));
    return { view, name, before: total(moved[0]), after: total(moved[1]), units: moved };
  });
  return { named, over, before: lead(named, over, before.sums), after: lead(named, over, after.sums),
    always: [before, after].map((when) => lead(named, over, when.always)), parts: parts.sort(most((part) => less(part.after, part.before))) };
}

// Of a reward of an output that decides, on a device told to `watch` before it: how much more the class `chosen` is worth at the last
// moment judged than it was thought to be, less when `by` is below 0; `always` and each of `parts`, the one that moved most first,
// how much of that they took. Null when no moment was judged.
export function taught({ judged, felt, chosen, before, after }) {
  if (judged === 0) return null;
  if (before === undefined) throw new Error("what a reward taught is kept by a device told to watch() before it");
  const then = namedRows(after), of = (rows) => total(rows.map((row) => row[chosen]));
  const parts = namedRows(before).map(({ view, name, rows }, k) => ({ view, name, by: less(of(then[k].rows), of(rows)) }));
  return { chosen, felt, by: less(after.sums[chosen], before.sums[chosen]), always: less(after.always[chosen], before.always[chosen]),
    parts: parts.sort(most((part) => part.by)) };
}

// Exact beyond 2^53 too, as `whole` gives it.
const less = (a, b) => whole(BigInt(a) - BigInt(b));
const total = (values) => whole(values.reduce((sum, value) => sum + BigInt(value), 0n));
const lead = (column, over, values) => (over === null ? values[column] : less(values[column], values[over]));
const firstLargest = (columns, values) => columns.reduce((first, column) => (first === null || values[column] > values[first] ? column : first), null);
const most = (size) => (a, b) => Math.abs(Number(size(b))) - Math.abs(Number(size(a))) || inOrder(a.view, b.view) || inOrder(a.name, b.name);
const inOrder = (a, b) => (a < b ? -1 : Number(a > b));
const namedRows = ({ columns, weighed }) => Object.entries(weighed).flatMap(([view, gives]) => Object.entries(gives).map(([name, rows]) =>
  ({ view, name, rows: rows.map((row) => labelled(columns, row)) })));

const units = (hears) => hears.reduce((all, { gives }) => gives.reduce((sum, [, count]) => sum + count, all), 0);
const className = (columns, k) => (k === NONE ? null : columns[k]);
// A whole number within `low` to `high`, or a refusal: handed over as it is, n³ would get 3 for 3.7, and 0 for a NaN or nothing.
const wholeNumber = (value, what, low = -(2 ** 31), high = 2 ** 31 - 1) => {
  if (!Number.isInteger(value) || value < low || value > high) throw new Error(`${what} is ${value}; n³ takes a whole number, ${low} to ${high}`);
  return value;
};
const frameBytes = (frame, name) => {
  if (frame instanceof Uint8Array || frame instanceof Uint8ClampedArray) return frame;
  const at = Array.from(frame).findIndex((value) => !Number.isInteger(value) || value < 0 || value > 255);
  if (at >= 0) throw new Error(`${name} holds ${frame[at]}; a frame is of whole numbers, 0 to 255`);
  return frame;
};
const classPlace = (columns, name) => {
  if (!columns.includes(name)) throw new Error(`${name} is none of ${columns.join(", ")}`);
  return columns.indexOf(name);
};
const byName = (named, read) => Object.fromEntries(named.map((one, k) => [one.name, read(one, k)]));
const labelled = (labels, values) => Object.fromEntries(labels.map((label, k) => [label, values[k]]));
const split = (gives, next) => Object.fromEntries(gives.map(([name, count]) => [name, Array.from({ length: count }, next)]));
const inTurn = (values) => { let k = 0; return () => values[k++]; };
const whole = (value) => (Number.isSafeInteger(Number(value)) ? Number(value) : value);
