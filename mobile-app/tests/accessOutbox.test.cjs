const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const filename = path.join(__dirname, '../src/services/accessOutbox.ts');
const output = ts.transpileModule(fs.readFileSync(filename, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
const compiled = { exports: {} };
vm.runInNewContext(output, { exports: compiled.exports, module: compiled });
const { AccessOutbox, eventId } = compiled.exports;
function storage() {
  const data = new Map();
  return { get length() { return data.size; }, key: i => [...data.keys()][i] || null,
    getItem: k => data.get(k) || null, setItem: (k, v) => data.set(k, v), removeItem: k => data.delete(k) };
}
function event(tenant = 'sibcruz') { return { evento_id: eventId(), tenant, visitante_id: 'anonymous', evento: 'palavra_dia_copiar_clique', recurso: 'Palavra do Dia', dispositivo: 'web', dados: {} }; }

test('offline click is persisted and retried with the same ID after reload', async () => {
  const store = storage();
  const click = event();
  const first = new AccessOutbox(store, async () => 'retry');
  first.enqueue(click);
  await first.flush();
  assert.equal(first.pending, 1);
  assert.equal(store.length, 1);
  let sent;
  const reloaded = new AccessOutbox(store, async item => { sent = item; return 'ok'; });
  await reloaded.flush();
  assert.equal(sent.evento_id, click.evento_id);
  assert.equal(reloaded.pending, 0);
  assert.equal(store.length, 0);
});
test('concurrent flushes and clicks preserve both events without double sending', async () => {
  let release;
  const wait = new Promise(resolve => { release = resolve; });
  const sent = [];
  const box = new AccessOutbox(storage(), async item => { sent.push(item.evento_id); if (sent.length === 1) await wait; return 'ok'; });
  const first = event(), second = event();
  box.enqueue(first);
  const flush = box.flush();
  box.enqueue(second);
  const concurrent = box.flush();
  release();
  await Promise.all([flush, concurrent]);
  assert.deepEqual(sent, [first.evento_id, second.evento_id]);
  assert.equal(box.pending, 0);
});
test('blocked storage does not prevent in-memory tracking', async () => {
  const blocked = { get length() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); }, removeItem() { throw new Error('blocked'); } };
  let count = 0;
  const box = new AccessOutbox(blocked, async () => { count++; return 'ok'; });
  box.enqueue(event());
  await box.flush();
  assert.equal(count, 1);
  assert.equal(box.pending, 0);
});
test('events retain their own tenant and do not remove unrelated local storage', async () => {
  const store = storage();
  store.setItem('other-setting', 'keep');
  const pending = new AccessOutbox(store, async () => 'retry');
  pending.enqueue(event('sibcruz'));
  pending.enqueue(event('pibcruz'));
  const tenants = [];
  const reloaded = new AccessOutbox(store, async item => { tenants.push(item.tenant); return 'ok'; });
  await reloaded.flush();
  assert.deepEqual(tenants.sort(), ['pibcruz', 'sibcruz']);
  assert.equal(store.getItem('other-setting'), 'keep');
});
test('temporary transport errors keep the click but invalid requests do not block the queue', async () => {
  const store = storage();
  const offline = new AccessOutbox(store, async () => { throw new Error('offline'); });
  offline.enqueue(event());
  await offline.flush();
  assert.equal(offline.pending, 1);
  const invalid = new AccessOutbox(store, async () => 'discard');
  await invalid.flush();
  assert.equal(invalid.pending, 0);
  assert.equal(store.length, 0);
});
test('event IDs are valid distinct UUIDs', () => {
  const ids = Array.from({length:100}, () => eventId());
  assert.equal(new Set(ids).size, 100);
  assert.ok(ids.every(id => /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(id)));
});
