const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const source = require("node:fs").readFileSync(require.resolve("../browser/progress.js"), "utf8");
class Storage {
  getItem(k) { return this[k] ?? null; }
  setItem(k, v) { this[k] = v; }
  removeItem(k) { delete this[k]; }
}
const load = localStorage => vm.runInNewContext(source + "\ncheckpoints", {localStorage});

test("resume fills gaps, isolates messages and retains no text", () => {
  const storage = new Storage();
  const part = {key:"abc", total:22, text:"private notes"};
  const first = load(storage);
  const state = first.read(part);
  for (const i of [0,1,3,1]) state.seen.add(i);
  state.last = 3;
  first.save(part,state);
  assert.ok(!JSON.stringify(storage).includes(part.text));
  const after = load(storage);
  const restored = after.read(part);
  assert.equal(restored.last,3);
  assert.equal(after.next(restored),2);
  restored.seen.add(2);
  assert.equal(after.next(restored),4);
  assert.equal(after.next(after.read({...part,key:"other"})),0);
  after.clear(part);
  assert.equal(after.next(after.read(part)),0);
});

test("ignore invalid checkpoints and cap retained queues", () => {
  const storage = new Storage();
  const api = load(storage);
  const part = {key:"first",total:2};
  api.save(part,{seen:new Set([-1,0]),last:0});
  assert.equal(api.read(part).seen.size,0);
  storage[Object.keys(storage)[0]] = "{";
  assert.equal(api.read(part).seen.size,0);
  for(let i=0;i<15;i++) api.save({...part,key:String(i)},api.read(part));
  assert.equal(Object.keys(storage).length,12);
});
