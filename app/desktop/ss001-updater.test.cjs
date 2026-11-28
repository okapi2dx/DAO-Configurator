const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { createHash } = require('node:crypto');
const fs = require('node:fs/promises');
const path = require('node:path');
const { createSS001Updater, EXPECTED_HASHES } = require('./ss001-updater.cjs');

const digest = data => createHash('sha256').update(data).digest('hex');
const hex = Buffer.from(':0400000001020304F2\n:00000001FF\n');
const executable = Buffer.from('synthetic updater fixture');

test('real SS001 V1.23 release has pinned SHA-256 identifiers', () => {
  assert.equal(EXPECTED_HASHES.hex, 'fdfa6ab7abd55a7370a438dc9571b266aad1783882858ec94b3f6f1cd9454d3c');
  assert.equal(EXPECTED_HASHES.exe, 'b84447627cce03c7600d135fc6001c75995f48118928feea74d515c412e23970');
});

test('verifies both vendor files, rechecks before launching and never passes shell arguments', async () => {
  const folder = await fs.mkdtemp(path.join(__dirname, 'test-ss001-'));
  const hexPath = path.join(folder, 'SS001_v1.23.hex');
  const exePath = path.join(folder, 'DAOupdate.exe');
  const calls = [];
  const updater = createSS001Updater((file, args, options) => {
    calls.push({ file, args, options });
    const child = new EventEmitter();
    child.unref = () => {};
    queueMicrotask(() => child.emit('spawn'));
    return child;
  }, { hex: digest(hex), exe: digest(executable) });
  try {
    await fs.writeFile(hexPath, hex);
    await assert.rejects(updater.select(hexPath), /ENOENT/);
    await fs.writeFile(exePath, Buffer.from('modified updater'));
    await assert.rejects(updater.select(hexPath), /照合に失敗/);
    await fs.writeFile(exePath, executable);
    assert.deepEqual(await updater.select(hexPath), { name: 'SS001_v1.23.hex', bytes: 4, version: '1.23', verified: true, updaterName: 'DAOupdate.exe' });
    await fs.writeFile(hexPath, Buffer.from('tampered HEX'));
    await assert.rejects(updater.launch(), /HEXと一致しません/);
    assert.equal(calls.length, 0);
    await fs.writeFile(hexPath, hex);
    assert.deepEqual(await updater.launch(), { success: true });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].file, exePath);
    assert.deepEqual(calls[0].args, []);
    assert.equal(calls[0].options.cwd, folder);
    assert.equal(calls[0].options.shell, false);
  } finally {
    await fs.rm(folder, { recursive: true, force: true });
  }
});
