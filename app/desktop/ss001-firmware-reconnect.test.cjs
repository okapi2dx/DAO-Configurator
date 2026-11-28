const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { promisify } = require('node:util');

const source = fs.readFileSync(path.join(__dirname, 'ss001-deadzone.cjs'), 'utf8');

function snapshot(extra = {}) {
  return {
    pulses: 3,
    gain: 15,
    gainMilli: 1500,
    sensorAB: 2,
    reverse: 0,
    digital: 1,
    persistent: true,
    holdMs: 77,
    debounceMs: [0, 1, 2, 3, 4, 5, 6],
    ...extra,
  };
}

function mockHelper(responses) {
  const calls = [];
  function execFile() {
    throw new Error('Unexpected callback invocation');
  }
  execFile[promisify.custom] = async (_program, args) => {
    calls.push(args);
    assert.ok(responses.length, 'unexpected helper invocation');
    const response = responses.shift();
    if (response instanceof Error) throw response;
    return { stdout: JSON.stringify(response) };
  };

  const module = { exports: {} };
  vm.runInNewContext(source, {
    module,
    __dirname,
    process: { platform: 'win32', env: {} },
    console,
    require: name => name === 'node:child_process'
      ? { execFile, spawn: () => { throw Error('unexpected spawn'); } }
      : require(name),
  });

  return { calls, access: module.exports.accessDeadzone };
}

test('REV966A Entry firmware readback succeeds without exposing a mode control', async () => {
  const { access, calls } = mockHelper([snapshot({
    revision: 0x966a,
    controllerMode: 1,
    activeControllerMode: 1,
  })]);

  const result = await access();

  assert.equal(result.pulses, 3);
  assert.equal(result.gainMilli, 1500);
  assert.equal(result.holdMs, 77);
  assert.equal(result.reverse, false);
  assert.equal(result.digital, true);
  assert.equal('controllerMode' in result, false);
  assert.equal('activeControllerMode' in result, false);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].some(argument => /Mode/.test(argument)), false);
});

test('older supported firmware without mode fields remains readable', async () => {
  const { access } = mockHelper([snapshot()]);
  const result = await access();

  assert.equal(result.pulses, 3);
  assert.equal(result.persistent, true);
  assert.equal('controllerMode' in result, false);
});

test('firmware reporting a non-Entry saved or active mode is rejected', async () => {
  for (const fields of [
    { controllerMode: 0, activeControllerMode: 1 },
    { controllerMode: 1, activeControllerMode: 0 },
    { controllerMode: 0 },
  ]) {
    const { access } = mockHelper([snapshot(fields)]);
    await assert.rejects(access(), /IIDX Entry Model/);
  }
});

test('settings writes do not pass controller mode or reconnect arguments', async () => {
  const { access, calls } = mockHelper([snapshot({ pulses: 12 })]);
  const result = await access(12);

  assert.equal(result.pulses, 12);
  assert.ok(calls[0].includes('-Pulses'));
  assert.ok(calls[0].includes('12'));
  assert.equal(calls[0].some(argument => /Mode/.test(argument)), false);
});
