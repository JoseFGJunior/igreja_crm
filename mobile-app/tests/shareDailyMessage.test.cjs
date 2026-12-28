const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const filename = path.join(__dirname, '../src/services/shareDailyMessage.ts');
const source = ts.transpileModule(fs.readFileSync(filename, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
const compiled = { exports: {} };
vm.runInNewContext(source, { exports: compiled.exports, module: compiled });
const { shareDailyMessage } = compiled.exports;
const message = { texto: 'Esperança e consolo\nFilipenses 4:4\natt. Pr.Junior seu servo.\nhttps://www.instagram.com/sibcruzdereboucas/', whatsapp_url: 'https://wa.me/?text=example' };
function unavailable() { throw new Error('Unexpected sharing destination'); }

test('web share sends the complete message as text and invokes it synchronously', async () => {
  let invoked = false;
  const result = shareDailyMessage(message, { platform: 'web', webShare: value => { invoked = true; assert.equal(value.text, message.texto); assert.equal(Object.keys(value).join(','), 'text'); return Promise.resolve(); }, nativeShare: unavailable, openUrl: unavailable });
  assert.equal(invoked, true);
  assert.equal(await result, 'shared');
});
test('cancelling the share sheet does not open WhatsApp or another destination', async () => {
  const result = await shareDailyMessage(message, { platform: 'web', webShare: () => Promise.reject({ name: 'AbortError' }), nativeShare: unavailable, openUrl: unavailable });
  assert.equal(result, 'cancelled');
});
test('a denied share operation reports failure without opening another destination', async () => {
  await assert.rejects(shareDailyMessage(message, { platform: 'web', webShare: () => Promise.reject(new Error('Denied')), nativeShare: unavailable, openUrl: unavailable }), /Denied/);
});
test('a browser without Web Share retains the WhatsApp link fallback', async () => {
  let opened;
  const result = await shareDailyMessage(message, { platform: 'web', nativeShare: unavailable, openUrl: async url => { opened = url; } });
  assert.equal(result, 'link');
  assert.equal(opened, message.whatsapp_url);
});
test('Android and iOS use the system share sheet with the complete message', async () => {
  for (const platform of ['android', 'ios']) {
    let shared;
    const result = await shareDailyMessage(message, { platform, nativeShare: async value => { shared = value.message; }, openUrl: unavailable });
    assert.equal(result, 'shared');
    assert.equal(shared, message.texto);
  }
});
