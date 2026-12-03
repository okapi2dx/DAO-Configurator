const assert = require('node:assert/strict');
const Module = require('node:module');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');

Object.defineProperty(process, 'platform', { value: 'win32' });
const children = [];
let completeWrite;
const fakeChildProcess = {
  spawn() {
    const child = new EventEmitter();
    child.stdout = new PassThrough();
    child.killed = false;
    child.kill = () => { child.killed = true; process.nextTick(() => child.emit('close')); };
    children.push(child);
    return child;
  },
  execFile(_exe, _args, _opts, callback) { completeWrite = callback; }
};
const originalLoad = Module._load;
Module._load = function(name, ...args) {
  return name === 'node:child_process' ? fakeChildProcess : originalLoad.call(this, name, ...args);
};
const { startChatterMonitor, stopPhaseMonitor, accessDeadzone } = require('../ss001-deadzone.cjs');
Module._load = originalLoad;

const reply = JSON.stringify({ pulses:0, gain:10, gainMilli:1000, holdMs:15,
  debounceMs:[2,0,0,0,0,0,0], persistent:true, sensorAB:0, reverse:0, digital:0 });
const waitForWrite = async () => { for (let i=0; !completeWrite && i<20; i++) await new Promise(r=>setImmediate(r)); assert.ok(completeWrite); };
(async () => {
  const events = [];
  await startChatterMonitor(value => events.push(value));
  const first = accessDeadzone(undefined,undefined,undefined,undefined,{field:2,value:2});
  await waitForWrite();
  assert.equal(children[0].killed,false,'monitor stays active during save');
  completeWrite(null,{ stdout:reply }); completeWrite = undefined;
  await first;
  assert.equal(children.length,1,'save keeps the existing monitor');
  assert.deepEqual(events,[],'intentional pause must not report failure');

  const second = accessDeadzone(undefined,undefined,undefined,undefined,{field:2,value:2});
  await waitForWrite();
  await stopPhaseMonitor(); // tab was closed during save
  completeWrite(null,{ stdout:reply }); completeWrite = undefined;
  await second;
  assert.equal(children.length,1,'closed tab must not restart monitor');
  console.log('PASS monitor continues during save and stops after tab closure');
})().catch(error => { console.error(error); process.exitCode=1; });
