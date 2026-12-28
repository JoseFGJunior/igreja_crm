const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
function moduleFor(location) {
  const source = fs.readFileSync(path.join(__dirname, '../src/services/initialScreen.ts'), 'utf8');
  const compiled = { exports: {} };
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
  vm.runInNewContext(code, { exports: compiled.exports, module: compiled, URLSearchParams, ...(location ? { location } : {}) });
  return compiled.exports;
}
const { initialScreen } = moduleFor();
test('shared links for every tenant open the prayer form', () => {
  for (const tenant of ['sibcruz', 'pibcruz', 'nova-igreja']) {
    assert.equal(initialScreen(`?tenant=${tenant}&screen=oracao`), 'oracao');
  }
});
test('ordinary app links continue opening the home screen', () => {
  assert.equal(initialScreen(), 'home');
  assert.equal(initialScreen('?tenant=sibcruz'), 'home');
});
test('unsupported destinations cannot redirect the app elsewhere', () => {
  for (const value of ['https://example.com', 'javascript:alert(1)', 'admin', '']) {
    assert.equal(initialScreen('?screen=' + encodeURIComponent(value)), 'home');
  }
});
test('runtime query opens prayer and environments without a browser remain valid', () => {
  assert.equal(moduleFor({ search: '?tenant=sibcruz&screen=oracao' }).initialScreenFromLocation(), 'oracao');
  assert.equal(moduleFor().initialScreenFromLocation(), 'home');
});
