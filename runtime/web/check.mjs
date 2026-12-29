// Whether the device in the page does what it did on the computer that built it: the same life (check.json, written by
// `n3 build --web`), compared after every tick over what it did, sent and learnt and all that is inside.
//
//   node out/<device>/web/check.mjs
import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { Device, changed, taught, why } from "../page/n3.js";

const page = new URL("../page/", import.meta.url), read = (name) => readFileSync(new URL(name, page));
const base = readdirSync(page).find((name) => name.endsWith(".n3b")).slice(0, -".n3b".length);
const life = JSON.parse(readFileSync(new URL("check.json", import.meta.url)));
if (life.format !== 1) throw new Error(`check.json is of format ${life.format}, and this check reads 1`);

const moments = life.moments.map((met) => Object.fromEntries(Object.entries(met).map(([name, told]) =>
  [name, typeof told === "string" ? new Uint8Array(Buffer.from(told, "base64")) : told])));
const device = await Device.open({ wasm: read(`${base}.wasm`), bundle: read(`${base}.n3b`), names: JSON.parse(read(`${base}.json`)) });
device.watch();

// The text n3e.parity's `canonical` writes.
function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value === null || typeof value !== "object") return typeof value === "bigint" ? String(value) : JSON.stringify(value);
  return `{${Object.keys(value).sort().map((name) => `${JSON.stringify(name)}:${canonical(value[name])}`).join(",")}}`;
}

function tell([call, ...given]) {
  try {
    if (call === "restart") {
      const kept = device.snapshot();
      device.restart();
      if (!device.load(kept)) throw new Error("n³ refuses its own snapshot");
    } else device[call](...given);
  } catch {
    return false;
  }
  return true;
}

const each = (named, read) => Object.fromEntries(Object.entries(named).map(([name, one]) => [name, read(one)]));
const hex = (bytes) => Buffer.from(bytes).toString("hex");
let spent = 0;
const differs = life.ticks.findIndex(({ moment, told, digest }, t) => {
  const refused = told.flatMap((said, k) => (tell(said) ? [] : [k])), start = performance.now();
  const does = device.tick(moments[moment]);
  spent += performance.now() - start;
  const seen = device.seen(), did = { does, sent: device.sent().map(hex), refused, seen, why: each(seen.outputs, why), changed: each(seen.words, changed),
    taught: each(seen.rewards, taught) };
  if (t % life.snapshotEvery === life.snapshotEvery - 1) did.learnt = hex(device.snapshot());
  return createHash("sha256").update(canonical(did)).digest("hex").slice(0, digest.length) !== digest;
});

if (differs >= 0) {
  console.error(`${base}: the page's device is NOT the one that was built: they part at tick ${differs}`);
  process.exit(1);
}
console.log(`${base}: ${life.ticks.length} ticks the same, over all that is inside; ${Math.round((1000 * spent) / life.ticks.length)} µs a tick`);
