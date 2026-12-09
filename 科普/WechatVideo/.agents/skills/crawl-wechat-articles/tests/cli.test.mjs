import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const cli = fileURLToPath(new URL('../scripts/weread_cli.mjs', import.meta.url));
test('CLI help explains direct mode without starting a service', () => {
  const r = spawnSync(process.execPath, [cli, 'help'], { encoding: 'utf8' });
  assert.equal(r.status, 0); assert.match(r.stdout, /login/); assert.match(r.stdout, /sync-history/); assert.match(r.stdout, /verify/);
});
test('CLI rejects unknown options before performing network requests', () => {
  const r = spawnSync(process.execPath, [cli, 'crawl', '--out', 'unused', '--dump-token'], { encoding: 'utf8' });
  assert.notEqual(r.status, 0); assert.match(r.stderr, /未知参数/);
});
test('status without a configured session is a successful local check', () => {
  const r = spawnSync(process.execPath, [cli, 'status', '--session', 'does-not-exist-for-test.json'], { encoding: 'utf8' });
  assert.equal(r.status, 0); assert.equal(JSON.parse(r.stdout).configured, false);
});
