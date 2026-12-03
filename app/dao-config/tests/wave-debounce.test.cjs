const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const source = path.join(__dirname, '../src/lib/types/wave-debounce.ts');
const mod = new Module(source, module);
mod.filename = source;
mod.paths = Module._nodeModulePaths(path.dirname(source));
mod._compile(ts.transpileModule(fs.readFileSync(source, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
}).outputText, source);
const { replayDebounce } = mod.exports;
for (let press = 0; press <= 16; press++) {
  for (let release = 0; release <= 16; release++) {
    for (let pattern = 0; pattern < 512; pattern++) {
      const edges = [{ timestamp: 0, buttonIndex: 0, pressed: false }];
      let raw = false;
      for (let tick = 1; tick <= 9; tick++) {
        const next = Boolean(pattern & (1 << (tick - 1)));
        if (next !== raw) edges.push({ timestamp: tick, buttonIndex: 0, pressed: next });
        raw = next;
      }
      const replay = replayDebounce(edges, [press * 10], [release * 10]);
      let accepted = false, deadline = 0, j = 0, reconstructed = false;
      for (let tick = 1; tick <= 9; tick++) {
        raw = Boolean(pattern & (1 << (tick - 1)));
        if (tick >= deadline && raw !== accepted) {
          accepted = raw;
          deadline = tick + (accepted ? press : release);
        }
        while (j < replay.length && replay[j].timestamp <= tick) reconstructed = replay[j++].pressed;
        assert.equal(reconstructed, accepted, `press=${press} release=${release} pattern=${pattern} tick=${tick}`);
      }
    }
  }
}
assert.deepEqual(replayDebounce([
  {timestamp:0,buttonIndex:0,pressed:false},
  {timestamp:10,buttonIndex:0,pressed:true},
  {timestamp:20,buttonIndex:0,pressed:false}
], [30], [100]).map(e => e.timestamp), [0,10,20]);
console.log('PASS lockout wave reconstruction for all thresholds and 512 input patterns');
