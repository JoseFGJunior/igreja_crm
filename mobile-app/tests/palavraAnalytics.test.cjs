const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const received = [];
function load(name, dependencies = {}) {
  const input = fs.readFileSync(path.join(__dirname, '../src/services/' + name + '.ts'), 'utf8');
  const output = ts.transpileModule(input, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
  const compiled = { exports: {} };
  vm.runInNewContext(output, { exports: compiled.exports, module: compiled, require: module => dependencies[module] });
  return compiled.exports;
}
const { registrarEventoPalavra } = load('palavraAnalytics', { './api': { registrarAcesso: (...args) => received.push(args) } });
const { shareDailyMessage } = load('shareDailyMessage');

test('opening the screen records its button source without needing a loaded word', () => {
  registrarEventoPalavra('palavra_dia_clique', undefined, { origem: 'home' });
  const [event, resource, data] = received.at(-1);
  assert.equal(event, 'palavra_dia_clique');
  assert.equal(resource, 'Palavra do Dia');
  assert.equal(data.origem, 'home');
});
test('share and copy analytics identify the displayed verse without copying the message or contacts', () => {
  registrarEventoPalavra('palavra_dia_whatsapp_clique', { data: '2026-12-10', ordem_ciclo: 1, referencia_biblica: 'Filipenses 4:4', reflexao: 'Private text not needed in analytics', compartilhamento: { texto: 'Full message', whatsapp_url: 'https://wa.me', instagram: 'https://instagram.com/profile' } }, { plataforma: 'web' });
  const data = received.at(-1)[2];
  assert.deepEqual(Object.keys(data).sort(), ['data_palavra', 'ordem_ciclo', 'plataforma', 'referencia']);
  assert.equal(data.referencia, 'Filipenses 4:4');
});
test('iOS dismissal is classified as cancellation rather than a completed share', async () => {
  const result = await shareDailyMessage({ texto: 'Word', whatsapp_url: 'https://wa.me' }, { platform: 'ios', nativeShare: async () => ({ action: 'dismissedAction' }), openUrl: async () => { throw new Error('Unexpected URL fallback'); } });
  assert.equal(result, 'cancelled');
});
