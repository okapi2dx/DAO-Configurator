const fs=require('node:fs'),assert=require('node:assert/strict'),ts=require('typescript');
const path=require('node:path');const base=path.join(__dirname,'src/lib/types/');const state=fs.readFileSync(base+'state.svelte.ts','utf8');
const disconnect=state.slice(state.indexOf('export async function onDisconnect'),state.indexOf('async function finishConnection')).replace('export ','');
const cfg=fs.readFileSync(base+'config.svelte.ts','utf8');const block=cfg.slice(cfg.indexOf('const pending = writeQueue.then'),cfg.indexOf('await pending;',cfg.indexOf('const pending = writeQueue.then'))+'await pending;'.length);
const hid=fs.readFileSync(base+'hid.ts','utf8');const prepare=hid.slice(hid.indexOf('export async function prepareSettingsDisconnect')).replace('export ','').replace("const { flushPendingConfigWrites } = await import('$lib/types/config.svelte');",'');
const code=ts.transpileModule(disconnect+'\n'+prepare+'\nasync function save(){'+block+'}',{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS}}).outputText;
const page=fs.readFileSync(path.join(__dirname,'src/routes/+page.svelte'),'utf8');assert.match(page,/async function prepareUsbModeSwitch\(\) \{ await prepareSettingsDisconnect\(\); await onDisconnect\(\); \}/);
const run=new Function('assert','fail',`return (async()=>{
 let release,sends=0,closes=0,reads=0;const device={sendFeatureReport:async()=>{sends++;if(fail)throw Error('write failed');},receiveFeatureReport:async()=>{reads++;},close:async()=>{closes++;}};
 const appState={device,boardInfo:{}};const navigator={hid:{removeEventListener(){}}};const closeDeviceBestEffort=async d=>d?.close();let writeQueue=new Promise(r=>release=r),latestWrite=writeQueue,lastConfigPacket,lastConfigDevice;
 const flushPendingConfigWrites=()=>latestWrite,data=new Uint8Array([1]),samePacket=()=>false,withTimeout=p=>p,ReportId={Config:1};
 ${code}
 const saving=save();const observed=saving.catch(()=>{});const switching=prepareSettingsDisconnect().then(()=>onDisconnect());
 const outcome=fail?assert.rejects(switching,/write failed/):switching;await Promise.resolve();assert.equal(appState.device,device);assert.equal(closes,0);release();await observed;await outcome;
 assert.equal(sends,1);assert.equal(closes,fail?0:1);assert.equal(reads,fail?0:1);if(fail)assert.equal(appState.device,device);
})()`);
(async()=>{await run(assert,false);await run(assert,true);console.log('PASS actual queue/readback barrier: pending save completes before close; failed save prevents disconnect and mode switch.');})().catch(e=>{console.error(e);process.exitCode=1});
